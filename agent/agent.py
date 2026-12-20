"""FireGuard AI — Lightweight Standalone Local Camera Agent.

Responsibilities:
- Discover authorized local USB/laptop cameras via OpenCV.
- Discover compatible ONVIF IP cameras on the authorized LAN via WS-Discovery.
- Maintain outbound authenticated HTTPS/HTTP connection to the FireGuard AI backend.
- Send periodic health metrics & camera statuses.
- Sync cameras assigned to this agent and capture RTSP/ONVIF/USB streams.
- Run optional local YOLO26 edge inference (using models/fire/best.pt) and report detections.

Usage:
    python agent.py --config config.json
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import platform
import signal
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse, urlunparse

import cv2
import numpy as np
import psutil
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | fireguard-agent | %(message)s",
)
logger = logging.getLogger("fireguard-agent")


class LocalCameraAgent:
    def __init__(self, config: Dict[str, Any]) -> None:
        self.server_url = config["server_url"].rstrip("/")
        self.api_key = config["agent_api_key"]
        self.heartbeat_interval = float(config.get("heartbeat_interval_seconds", 10))
        self.discovery_interval = float(config.get("discovery_interval_seconds", 60))
        self.enable_webcam = bool(config.get("enable_local_webcam_discovery", True))
        self.max_webcam_idx = int(config.get("local_webcam_max_index", 4))
        self.enable_onvif = bool(config.get("enable_onvif_discovery", True))
        self.enable_local_yolo = bool(config.get("enable_local_yolo", False))
        self.model_path = Path(config.get("model_path", "../models/fire/best.pt"))
        self.conf_threshold = float(config.get("confidence_threshold", 0.45))
        self.default_fps = float(config.get("inference_fps", 3.0))
        self.send_frames = bool(config.get("send_annotated_frames", True))

        self.headers = {"X-Agent-Key": self.api_key, "Content-Type": "application/json"}
        self._stop_event = threading.Event()
        self._discovered: List[Dict[str, Any]] = []
        self._workers: Dict[int, threading.Thread] = {}
        self._worker_stops: Dict[int, threading.Event] = {}
        self._camera_statuses: Dict[int, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._yolo = None
        self._yolo_lock = threading.Lock()

    def _load_yolo_if_enabled(self) -> None:
        if not self.enable_local_yolo:
            return
        if not self.model_path.exists():
            logger.error("Local YOLO enabled, but weights not found at %s. Reporting frames only.", self.model_path)
            return
        try:
            from ultralytics import YOLO
            self._yolo = YOLO(str(self.model_path))
            logger.info("Loaded local YOLO26 edge model: %s", self.model_path)
        except Exception as exc:
            logger.error("Failed to load local YOLO26 model: %s", exc)

    def discover_devices(self) -> List[Dict[str, Any]]:
        found: List[Dict[str, Any]] = []
        if self.enable_webcam:
            backend = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY
            for idx in range(self.max_webcam_idx):
                cap = None
                try:
                    cap = cv2.VideoCapture(idx, backend)
                    if not cap.isOpened():
                        cap.release()
                        cap = cv2.VideoCapture(idx)
                    if cap.isOpened():
                        ok, _ = cap.read()
                        found.append(
                            {
                                "name": f"Agent Local Camera #{idx} ({socket.gethostname()})",
                                "connection_type": "webcam" if idx == 0 else "usb",
                                "device_index": idx,
                                "status": "available" if ok else "detected_no_frame",
                                "notes": "Discovered locally by FireGuard Camera Agent.",
                            }
                        )
                except Exception:
                    pass
                finally:
                    if cap is not None:
                        cap.release()

        if self.enable_onvif:
            try:
                from wsdiscovery.discovery import ThreadedWSDiscovery
                from wsdiscovery import QName

                wsd = ThreadedWSDiscovery()
                wsd.start()
                try:
                    services = wsd.searchServices(
                        types=[QName("http://www.onvif.org/ver10/network/wsdl", "NetworkVideoTransmitter")],
                        timeout=2.0,
                    )
                    seen = set()
                    for svc in services:
                        for xaddr in svc.getXAddrs() or []:
                            parsed = urlparse(xaddr)
                            host = parsed.hostname or ""
                            port = parsed.port or 80
                            if host and (host, port) not in seen:
                                seen.add((host, port))
                                found.append(
                                    {
                                        "name": f"ONVIF Camera ({host})",
                                        "connection_type": "onvif",
                                        "ip_address": host,
                                        "port": port,
                                        "suggested_url": f"rtsp://{host}:554/stream1",
                                        "requires_credentials": True,
                                        "status": "available",
                                        "notes": f"ONVIF endpoint {xaddr}",
                                    }
                                )
                finally:
                    wsd.stop()
            except Exception as exc:
                logger.info("ONVIF discovery unavailable: %s", exc)
        return found

    def _build_source(self, cam: Dict[str, Any]) -> Any:
        if cam["camera_type"] in ("usb", "webcam"):
            return int(cam.get("device_index") or 0)
        raw_url = (cam.get("connection_url") or "").strip()
        user = cam.get("username")
        pwd = cam.get("password")
        if user and pwd and "://" in raw_url:
            p = urlparse(raw_url)
            if not p.username:
                netloc = f"{quote(user, safe='')}:{quote(pwd, safe='')}@{p.hostname}"
                if p.port:
                    netloc = f"{netloc}:{p.port}"
                raw_url = urlunparse((p.scheme, netloc, p.path, p.params, p.query, p.fragment))
        return raw_url

    def _camera_loop(self, cam: Dict[str, Any], stop_ev: threading.Event) -> None:
        cid = int(cam["id"])
        name = cam.get("name", f"Camera {cid}")
        fps = float(cam.get("target_fps") or self.default_fps)
        interval = 1.0 / max(0.5, fps)
        conf = float(cam.get("confidence_threshold") or self.conf_threshold)

        while not stop_ev.is_set() and not self._stop_event.is_set():
            try:
                src = self._build_source(cam)
                cap = cv2.VideoCapture(src)
                if not cap.isOpened():
                    raise ConnectionError("Unable to open camera source")

                with self._lock:
                    self._camera_statuses[cid] = {
                        "camera_id": cid,
                        "connection_status": "connected",
                        "ai_active": self._yolo is not None,
                        "last_error": None,
                    }

                last_send = 0.0
                while not stop_ev.is_set() and not self._stop_event.is_set():
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        raise ConnectionError("Camera stream ended")
                    now = time.monotonic()
                    if (now - last_send) < interval:
                        time.sleep(0.05)
                        continue
                    last_send = now

                    detections: List[Dict[str, Any]] = []
                    h, w = frame.shape[:2]
                    if self._yolo is not None:
                        with self._yolo_lock:
                            results = self._yolo.predict(source=frame, conf=conf, verbose=False)
                        if results and results[0].boxes is not None:
                            names = self._yolo.names or {}
                            for xyxy, score, cls_id in zip(
                                results[0].boxes.xyxy.cpu().numpy(),
                                results[0].boxes.conf.cpu().numpy(),
                                results[0].boxes.cls.cpu().numpy(),
                            ):
                                x1, y1, x2, y2 = [int(max(0, round(float(v)))) for v in xyxy]
                                lbl = str(names.get(int(cls_id), cls_id)).lower()
                                detections.append(
                                    {
                                        "label": lbl,
                                        "class_id": int(cls_id),
                                        "confidence": float(score),
                                        "bbox": [x1, y1, x2, y2],
                                        "bbox_norm": [x1 / max(w, 1), y1 / max(h, 1), x2 / max(w, 1), y2 / max(h, 1)],
                                    }
                                )
                                if lbl in ("fire", "smoke"):
                                    color = (36, 36, 239) if lbl == "fire" else (11, 158, 245)
                                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                                    cv2.putText(frame, f"{lbl.upper()} {score*100:.1f}%", (x1, max(20, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)

                    payload: Dict[str, Any] = {
                        "camera_id": cid,
                        "detections": detections,
                        "model_name": self.model_path.name if self._yolo is not None else "agent-relay",
                    }
                    if self.send_frames:
                        resized = frame if w <= 960 else cv2.resize(frame, (960, int(h * (960.0 / w))))
                        ok_enc, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
                        if ok_enc:
                            payload["frame_base64"] = base64.b64encode(buf.tobytes()).decode("ascii")

                    try:
                        requests.post(
                            f"{self.server_url}/api/agents/detections",
                            headers=self.headers,
                            json=payload,
                            timeout=10,
                        )
                    except Exception as exc:
                        logger.warning("Failed to report frame for camera %s (%s): %s", cid, name, exc)
                cap.release()
            except Exception as exc:
                with self._lock:
                    self._camera_statuses[cid] = {
                        "camera_id": cid,
                        "connection_status": "reconnecting",
                        "ai_active": False,
                        "last_error": str(exc)[:200],
                    }
                logger.warning("Camera %s (%s) error: %s — retrying in 5s", cid, name, exc)
                stop_ev.wait(5.0)

    def _sync_cameras(self) -> None:
        try:
            resp = requests.get(f"{self.server_url}/api/agents/cameras", headers=self.headers, timeout=10)
            if not resp.ok:
                logger.warning("Camera sync HTTP %s: %s", resp.status_code, resp.text[:200])
                return
            cams = resp.json().get("cameras", [])
            desired_ids = {int(c["id"]) for c in cams if c.get("monitoring_desired")}
            with self._lock:
                for cid in list(self._workers.keys()):
                    if cid not in desired_ids:
                        self._worker_stops[cid].set()
                        self._workers.pop(cid, None)
                        self._worker_stops.pop(cid, None)
                for cam in cams:
                    cid = int(cam["id"])
                    if cam.get("monitoring_desired") and cid not in self._workers:
                        ev = threading.Event()
                        t = threading.Thread(target=self._camera_loop, args=(cam, ev), daemon=True)
                        self._worker_stops[cid] = ev
                        self._workers[cid] = t
                        t.start()
                        logger.info("Started agent capture worker for camera %s (%s)", cid, cam.get("name"))
        except Exception as exc:
            logger.warning("Camera sync failed: %s", exc)

    def _send_heartbeat(self) -> None:
        with self._lock:
            statuses = list(self._camera_statuses.values())
        payload = {
            "hostname": socket.gethostname(),
            "os_info": f"{platform.system()} {platform.release()}",
            "version": "1.0.0",
            "metrics": {
                "cpu_percent": psutil.cpu_percent(interval=None),
                "ram_percent": psutil.virtual_memory().percent,
                "active_workers": len(self._workers),
            },
            "discovered_devices": self._discovered,
            "camera_statuses": statuses,
        }
        try:
            resp = requests.post(
                f"{self.server_url}/api/agents/heartbeat",
                headers=self.headers,
                json=payload,
                timeout=10,
            )
            if resp.status_code in (401, 403):
                logger.error("Agent authentication rejected (HTTP %s). Key may be revoked.", resp.status_code)
                self._stop_event.set()
            elif not resp.ok:
                logger.warning("Heartbeat HTTP %s", resp.status_code)
        except Exception as exc:
            logger.warning("Heartbeat failed: %s", exc)

    def run(self) -> None:
        self._load_yolo_if_enabled()
        logger.info("FireGuard Camera Agent connecting to %s", self.server_url)
        last_disc = 0.0
        while not self._stop_event.is_set():
            now = time.monotonic()
            if (now - last_disc) >= self.discovery_interval:
                last_disc = now
                self._discovered = self.discover_devices()
                logger.info("Discovery complete: found %s device(s).", len(self._discovered))
            self._send_heartbeat()
            self._sync_cameras()
            self._stop_event.wait(self.heartbeat_interval)

        for ev in self._worker_stops.values():
            ev.set()
        logger.info("FireGuard Camera Agent stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="FireGuard AI Local Camera Agent")
    parser.add_argument("--config", default="config.json", help="Path to agent config JSON file")
    args = parser.parse_args()

    cfg_path = Path(args.config)
    if not cfg_path.exists():
        logger.error("Config file not found: %s. Copy config.example.json to config.json and set agent_api_key.", cfg_path)
        sys.exit(1)

    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    if not config.get("agent_api_key") or "PASTE_KEY" in config["agent_api_key"]:
        logger.error("Set a valid agent_api_key from the FireGuard AI web dashboard before starting.")
        sys.exit(1)

    agent = LocalCameraAgent(config)
    signal.signal(signal.SIGINT, lambda *_: agent._stop_event.set())
    signal.signal(signal.SIGTERM, lambda *_: agent._stop_event.set())
    agent.run()


if __name__ == "__main__":
    main()
