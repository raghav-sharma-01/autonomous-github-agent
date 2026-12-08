/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        canvas: '#090b10',
        panel: '#11141c',
        line: '#242834',
        muted: '#8991a3',
        lilac: '#a996ff',
      },
      boxShadow: {
        panel: '0 18px 50px rgba(0, 0, 0, .24)',
      },
    },
  },
  plugins: [],
};
