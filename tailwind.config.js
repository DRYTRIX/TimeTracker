const defaultTheme = require('tailwindcss/defaultTheme');

/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: 'class',
  safelist: [
    'pb-safe',
    // Reminder toast classes built dynamically by app/static/idle.js
    // (file is not in tailwind content scan; safelist guarantees they ship)
    { pattern: /^bg-(blue|purple|green|amber)-(100|200|300|600|700|800|900)$/, variants: ['hover', 'dark', 'dark:hover'] },
    { pattern: /^bg-(blue|purple|green|amber)-900\/30$/, variants: ['dark'] },
    { pattern: /^text-(blue|purple|green|amber)-(100|300|700|900)$/, variants: ['dark'] },
    { pattern: /^border-(blue|purple|green|amber)-(300|700)$/, variants: ['dark'] },
  ],
  content: [
    './app/templates/**/*.html',
    './app/static/src/**/*.js',
    // These scripts build overlays and highlights with classes like z-[110] and z-[9999].
    // Without their paths the classes are never generated and the overlays sit below the top bar and bottom nav.
    './app/static/support-ui.js',
    './app/static/onboarding.js',
    './app/static/onboarding-enhanced.js',
    './app/static/idle.js',
    // confirm-dialog.js builds its overlay with z-[2000]; without this path the
    // class is never generated and the dialog opens behind page modals.
    './app/static/js/confirm-dialog.js',
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', ...defaultTheme.fontFamily.sans],
        // Chronograph display face for headings / page titles
        display: ['"IBM Plex Sans"', 'Inter', ...defaultTheme.fontFamily.sans],
      },
      colors: {
        primary: {
          // Chronograph steel blue
          50: '#eef4fb',
          100: '#d9e6f5',
          200: '#b3cdeb',
          300: '#7eabd9',
          400: '#4a84c0',
          500: '#2f66a8',
          600: '#1B4D89',
          700: '#163A66',
          800: '#122f52',
          900: '#0f2744',
          950: '#0a1829',
          DEFAULT: '#1B4D89',
          // Back-compat for `hover:bg-primary-dark` etc.
          dark: '#163A66',
        },
        secondary: {
          50: '#f0fdfa',
          100: '#ccfbf1',
          200: '#99f6e4',
          300: '#5eead4',
          400: '#2DD4BF',
          500: '#2DD4BF',
          600: '#14b8a6',
          700: '#0f766e',
          800: '#115e59',
          900: '#134e4a',
          DEFAULT: '#2DD4BF',
          dark: '#14b8a6',
        },
        // Live / running timer accent (copper)
        live: {
          50: '#fff7ed',
          100: '#ffedd5',
          500: '#ea580c',
          600: '#C2410C',
          700: '#9a3412',
          DEFAULT: '#C2410C',
        },
        // Semantic colors
        success: {
          50: '#ecfdf5',
          100: '#d1fae5',
          500: '#10b981',
          600: '#059669',
          700: '#047857',
          DEFAULT: '#10b981',
        },
        warning: {
          50: '#fffbeb',
          100: '#fef3c7',
          500: '#f59e0b',
          600: '#d97706',
          700: '#b45309',
          DEFAULT: '#f59e0b',
        },
        danger: {
          50: '#fff1f2',
          100: '#ffe4e6',
          500: '#ef4444',
          600: '#dc2626',
          700: '#b91c1c',
          DEFAULT: '#ef4444',
        },
        info: {
          50: '#eff6ff',
          100: '#dbeafe',
          500: '#3b82f6',
          600: '#2563eb',
          700: '#1d4ed8',
          DEFAULT: '#3b82f6',
        },

        // Neutrals (slate-based) + compatibility aliases used throughout templates
        'background-light': '#f8fafc', // slate-50
        'background-dark': '#0b1220', // deep slate-ish
        'card-light': '#ffffff',
        'card-dark': '#0f172a', // slate-900
        'text-light': '#0f172a', // slate-900
        'text-dark': '#e2e8f0', // slate-200
        'text-muted-light': '#64748b', // slate-500
        'text-muted-dark': '#94a3b8', // slate-400
        'border-light': '#e2e8f0', // slate-200
        'border-dark': '#334155', // slate-700
      },
      borderRadius: {
        // Additive tokens (avoid overriding Tailwind defaults)
        tt: '0.75rem',
        'tt-lg': '1rem',
        'tt-xl': '1.25rem',
      },
      boxShadow: {
        // Additive tokens (avoid overriding Tailwind defaults)
        'tt-soft': '0 1px 2px rgba(15, 23, 42, 0.04), 0 2px 6px rgba(15, 23, 42, 0.06)',
        'tt-card': '0 1px 2px rgba(15, 23, 42, 0.06), 0 6px 18px rgba(15, 23, 42, 0.08)',
        'tt-lifted': '0 10px 25px rgba(15, 23, 42, 0.14), 0 4px 10px rgba(15, 23, 42, 0.08)',
      },
      spacing: {
        // Additive tokens (avoid overriding Tailwind defaults)
        'tt-xs': '0.375rem',
        'tt-sm': '0.625rem',
        'tt-md': '0.875rem',
        'tt-lg': '1.125rem',
        'tt-xl': '1.375rem',
      },
    },
  },
  plugins: [],
}
