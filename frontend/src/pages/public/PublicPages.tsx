import React from 'react';
import { Link } from 'react-router-dom';
import {
  Bell,
  Camera,
  Check,
  Cpu,
  Flame,
  Lock,
  MonitorPlay,
  ShieldCheck,
  Wifi,
} from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';

function PublicNav() {
  const { user } = useAuth();
  return (
    <header className="bg-navy-950 border-b border-navy-800 sticky top-0 z-30">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2.5 text-white">
          <div className="h-8 w-8 rounded-lg bg-red-600 flex items-center justify-center">
            <Flame className="h-5 w-5" />
          </div>
          <span className="font-bold tracking-tight">FireGuard AI</span>
        </Link>
        <nav className="hidden md:flex items-center gap-6 text-sm text-slate-300">
          <Link to="/features" className="hover:text-white">Features</Link>
          <Link to="/pricing" className="hover:text-white">Pricing</Link>
        </nav>
        <div className="flex items-center gap-3">
          {user ? (
            <Link to={user.role === 'admin' ? '/admin' : '/app'} className="btn-primary">
              Open Console
            </Link>
          ) : (
            <>
              <Link to="/login" className="text-sm font-medium text-slate-300 hover:text-white px-2">
                Log In
              </Link>
              <Link to="/register" className="btn-primary">
                Get Started
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}

export function LandingPage() {
  const { needsAdminSetup } = useAuth();
  return (
    <div className="min-h-screen bg-white flex flex-col">
      <PublicNav />
      {needsAdminSetup && (
        <div className="bg-amber-500 text-navy-950 text-xs font-semibold px-4 py-2 text-center">
          First-time deployment detected: No administrator account exists yet.{' '}
          <Link to="/setup-admin" className="underline font-bold">
            Complete One-Time Admin Setup →
          </Link>
        </div>
      )}

      {/* Hero */}
      <section className="bg-navy-950 text-white py-20 px-4 sm:px-6">
        <div className="max-w-5xl mx-auto text-center">
          <div className="inline-flex items-center gap-2 rounded-full bg-red-600/15 border border-red-500/30 px-3 py-1 text-xs font-semibold text-red-300 mb-6">
            <Flame className="h-3.5 w-3.5" /> Powered by Your Trained YOLO26 Fire & Smoke Model
          </div>
          <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight leading-tight">
            Commercial CCTV Fire Detection,<br />Built for Real Installations
          </h1>
          <p className="mt-5 text-lg text-slate-300 max-w-2xl mx-auto">
            Connect existing RTSP IP cameras, ONVIF devices, USB webcams, and compatible Wi-Fi streams.
            Verify real fire incidents with multi-frame confirmation, audible dashboard alarms, and encrypted tenant isolation.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link to="/register" className="btn-primary px-6 py-3 text-base">
              Create Customer Account
            </Link>
            <Link to="/features" className="inline-flex items-center rounded-lg border border-slate-600 px-6 py-3 text-base font-medium text-slate-200 hover:bg-navy-800">
              Explore Architecture
            </Link>
          </div>
          <p className="mt-5 text-xs text-slate-400">
            Supports standard RTSP, ONVIF WS-Discovery, and local USB/UVC webcams. Universal compatibility with proprietary Bluetooth/Wi-Fi cameras is not claimed.
          </p>
        </div>
      </section>

      {/* Capabilities */}
      <section className="py-16 px-4 sm:px-6 max-w-7xl mx-auto w-full">
        <div className="grid md:grid-cols-3 gap-6">
          {[
            { icon: Camera, title: 'Multi-Source Camera Engine', desc: 'Auto-discover authorized USB webcams and LAN ONVIF cameras, or add RTSP/Wi-Fi streams manually with encrypted credentials.' },
            { icon: Cpu, title: 'Real YOLO26 Inference', desc: 'Loads your trained best.pt model with CUDA acceleration and automatic CPU fallback. Never substitutes unrelated pretrained models.' },
            { icon: Bell, title: 'Confirmed Alarm Pipeline', desc: 'Consecutive-frame/time-window confirmation cuts single-frame false alarms. Triggers audible sirens, snapshots, browser WS, FCM push, and email.' },
            { icon: MonitorPlay, title: 'Live Annotated Feeds', desc: 'Efficient MJPEG streaming with short-lived single-camera tokens, bounding boxes, model confidence, and camera status HUD.' },
            { icon: ShieldCheck, title: 'Admin Controls & Quotas', desc: 'Backend-enforced camera limits, per-user module permissions, account lock/suspend, session revocation, and full audit logs.' },
            { icon: Lock, title: 'Security by Design', desc: 'Argon2id hashing, refresh-token rotation with reuse detection, Fernet-encrypted camera passwords, and strict tenant isolation.' },
          ].map((f) => (
            <div key={f.title} className="card p-6">
              <div className="h-10 w-10 rounded-lg bg-navy-900 text-red-500 flex items-center justify-center mb-4">
                <f.icon className="h-5 w-5" />
              </div>
              <h3 className="font-bold text-slate-900">{f.title}</h3>
              <p className="mt-2 text-sm text-slate-600 leading-relaxed">{f.desc}</p>
            </div>
          ))}
        </div>
      </section>

      <footer className="mt-auto bg-navy-950 text-slate-400 py-8 px-4 text-center text-xs border-t border-navy-800 space-y-2">
        <div>
          FireGuard AI — Commercial CCTV Fire Detection Platform. Model confidence scores indicate prediction likelihood and are not guaranteed detection accuracy.
        </div>
        <div className="flex items-center justify-center gap-4">
          <Link to="/features" className="hover:text-white">Features</Link>
          <Link to="/pricing" className="hover:text-white">Pricing</Link>
          <Link to="/privacy" className="hover:text-white">Privacy Policy</Link>
          <Link to="/terms" className="hover:text-white">Terms of Service</Link>
        </div>
      </footer>
    </div>
  );
}

export function FeaturesPage() {
  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      <PublicNav />
      <div className="max-w-5xl mx-auto px-4 sm:px-6 py-14">
        <h1 className="text-3xl font-extrabold text-slate-900">Platform Features & Compatibility</h1>
        <p className="mt-2 text-slate-600">Honest, maintainable commercial architecture designed to run on standard customer hardware.</p>
        <div className="mt-8 grid md:grid-cols-2 gap-6">
          {[
            {
              icon: Wifi,
              title: 'Standard Protocol Camera Support',
              items: [
                'RTSP / Wi-Fi RTSP IP CCTV cameras & NVRs',
                'ONVIF WS-Discovery on authorized local LAN',
                'USB & laptop webcams via OpenCV',
                'Manual URL / IP / port entry for any compatible stream',
                'Outbound-authenticated Local Camera Agent for remote sites',
              ],
            },
            {
              icon: Cpu,
              title: 'YOLO26 Detection & Event Logic',
              items: [
                'Configurable weights path (default: models/fire/best.pt)',
                'GPU (CUDA) with VRAM monitoring + automatic CPU fallback',
                'Configurable confidence, IoU, FPS, and target classes',
                'States: clear → verifying (detected) → confirmed → cleared',
                'Evidence snapshot capture with bounding boxes & timestamps',
              ],
            },
            {
              icon: ShieldCheck,
              title: 'Commercial Multi-Tenant Governance',
              items: [
                'Strict tenant isolation across cameras, events & snapshots',
                'Admin-configured per-user camera and agent quotas',
                'Per-module toggles (detection, discovery, push, email, snapshots)',
                'Account suspension immediately halts active monitoring',
                'Full admin activity audit log & database backup utility',
              ],
            },
            {
              icon: Bell,
              title: 'Reliable Alerting & Delivery Tracking',
              items: [
                'Real-time authenticated WebSocket alerts & Web Audio siren',
                'Firebase Cloud Messaging (FCM HTTP v1) when credentials supplied',
                'Optional SMTP email notifications with retry support',
                'Mute alarm audio without disabling fire detection',
                'Transparent delivery status (delivered/sent/failed/unconfigured)',
              ],
            },
          ].map((sec) => (
            <div key={sec.title} className="card p-6">
              <div className="flex items-center gap-2.5 mb-3">
                <sec.icon className="h-5 w-5 text-red-600" />
                <h2 className="font-bold text-slate-900">{sec.title}</h2>
              </div>
              <ul className="space-y-2 text-sm text-slate-600">
                {sec.items.map((it) => (
                  <li key={it} className="flex items-start gap-2">
                    <Check className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                    <span>{it}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function PricingPage() {
  const plans = [
    { name: 'Starter', price: '$49', cameras: '2 Cameras', desc: 'Small shops, offices & single-site monitoring.', features: ['YOLO26 real-time detection', 'Browser alerts & audible siren', 'Event history & snapshots', 'Encrypted camera credentials'] },
    { name: 'Business', price: '$129', cameras: '10 Cameras', desc: 'Warehouses, restaurants & commercial buildings.', features: ['Everything in Starter', 'Local Camera Agent support', 'FCM mobile push & SMTP email', 'Priority GPU/CPU scheduling'], highlight: true },
    { name: 'Enterprise', price: 'Custom', cameras: 'Custom Quota', desc: 'Multi-site operators & managed CCTV integrators.', features: ['Everything in Business', 'PostgreSQL multi-tenant deployment', 'Custom camera & agent allocations', 'Dedicated license management & audit logs'] },
  ];
  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      <PublicNav />
      <div className="max-w-6xl mx-auto px-4 sm:px-6 py-14 w-full">
        <div className="text-center mb-12">
          <h1 className="text-3xl font-extrabold text-slate-900">Simple Commercial Licensing</h1>
          <p className="mt-2 text-slate-600">Administrators control exact camera limits and module permissions per customer account.</p>
        </div>
        <div className="grid md:grid-cols-3 gap-6">
          {plans.map((p) => (
            <div key={p.name} className={`card p-6 flex flex-col ${p.highlight ? 'ring-2 ring-red-600' : ''}`}>
              <div className="text-sm font-bold text-red-600 uppercase">{p.name}</div>
              <div className="mt-2 flex items-baseline gap-1">
                <span className="text-4xl font-extrabold text-slate-900">{p.price}</span>
                {p.price !== 'Custom' && <span className="text-sm text-slate-500">/mo</span>}
              </div>
              <div className="mt-1 text-sm font-semibold text-navy-900">{p.cameras}</div>
              <p className="mt-2 text-sm text-slate-600">{p.desc}</p>
              <ul className="mt-5 space-y-2.5 text-sm text-slate-700 flex-1">
                {p.features.map((f) => (
                  <li key={f} className="flex items-start gap-2">
                    <Check className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" /> {f}
                  </li>
                ))}
              </ul>
              <Link to="/register" className={`mt-6 w-full ${p.highlight ? 'btn-primary' : 'btn-navy'}`}>
                Get Started
              </Link>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function PrivacyPolicyPage() {
  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      <PublicNav />
      <main className="max-w-3xl mx-auto px-4 sm:px-6 py-12 space-y-5 text-sm text-slate-700 leading-relaxed">
        <h1 className="text-3xl font-extrabold text-slate-900">Privacy Policy</h1>
        <p className="text-xs text-slate-500">Effective Date: December 2026</p>
        <section className="card p-6 space-y-3">
          <h2 className="font-bold text-slate-900">1. Data We Collect</h2>
          <p>FireGuard AI collects account information (name, email, company name), camera connection metadata, Fernet-encrypted camera stream credentials, detection event logs, evidence snapshots (when enabled), and notification delivery logs.</p>
          <h2 className="font-bold text-slate-900">2. Credential &amp; Tenant Isolation</h2>
          <p>Camera usernames, passwords, and stream URLs are encrypted at rest using Fernet symmetric encryption and are never exposed in API responses, browser URLs, or logs. Each customer account is isolated at the database and API layer.</p>
          <h2 className="font-bold text-slate-900">3. Data Retention &amp; Deletion</h2>
          <p>You may permanently delete your account and all associated cameras, events, notifications, and snapshot files at any time from <strong>Account Settings → Delete Account</strong>.</p>
        </section>
      </main>
    </div>
  );
}

export function TermsPage() {
  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      <PublicNav />
      <main className="max-w-3xl mx-auto px-4 sm:px-6 py-12 space-y-5 text-sm text-slate-700 leading-relaxed">
        <h1 className="text-3xl font-extrabold text-slate-900">Terms of Service</h1>
        <p className="text-xs text-slate-500">Effective Date: December 2026</p>
        <section className="card p-6 space-y-3">
          <h2 className="font-bold text-slate-900">1. Authorized Camera Use</h2>
          <p>You may only connect cameras and local networks that you own or are explicitly authorized to monitor. You are responsible for complying with local CCTV, privacy, and workplace signage laws.</p>
          <h2 className="font-bold text-slate-900">2. AI Detection Disclaimer</h2>
          <p>FireGuard AI provides automated computer-vision assistance using YOLO26. Model confidence scores are not guaranteed detection accuracy, and delivered notifications do not replace certified UL/EN life-safety fire alarm panels or human emergency response.</p>
          <h2 className="font-bold text-slate-900">3. Account Quotas &amp; Suspension</h2>
          <p>Administrators manage camera limits and module permissions per account. Suspended or disabled accounts cannot run live monitoring or access protected APIs.</p>
        </section>
      </main>
    </div>
  );
}

export function NotFoundPage() {
  return (
    <div className="min-h-screen bg-navy-950 text-white flex flex-col">
      <PublicNav />
      <main className="flex-1 flex items-center justify-center p-6">
        <div className="text-center space-y-4 max-w-md">
          <div className="text-6xl font-extrabold text-red-500">404</div>
          <h1 className="text-2xl font-bold">Page Not Found</h1>
          <p className="text-sm text-slate-400">The requested route does not exist or has been moved.</p>
          <Link to="/" className="btn-primary inline-flex">Return Home</Link>
        </div>
      </main>
    </div>
  );
}
