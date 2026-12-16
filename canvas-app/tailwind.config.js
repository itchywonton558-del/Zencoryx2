/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      colors: {
        brand: {
          50: '#eef6ff',
          100: '#d8ebff',
          500: '#1d6feb',
          600: '#1558c4',
          700: '#10449a',
        },
        kalshi: {
          yes: '#059669',
          no: '#dc2626',
          warn: '#d97706',
        },
      },
    },
  },
  plugins: [],
};
