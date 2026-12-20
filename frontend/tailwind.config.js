/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#070C17',
          900: '#0B1221',
          800: '#111B30',
          700: '#1C2942',
        },
      },
    },
  },
  plugins: [],
};
