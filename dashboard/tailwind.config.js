export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: '#0E1B2C', 2: '#1C2B40', 3: '#16243A', soft: '#A9B6C6' },
        canvas: '#F4F5F1',
        line: { DEFAULT: '#E3E6DF', strong: '#D5DAD2' },
        muted: '#5B6573',
        brand: { 50: '#F0FAF8', 100: '#DDF3EF', 300: '#5EEAD4', 400: '#14B8A6', 600: '#0B7A6F', 700: '#075A52' },
        warm: { 100: '#FFF1D6', 300: '#F4A261', 800: '#7A4A00' },
        alert: { 100: '#FFE7DF', 800: '#8A2E14' },
        stage: { DEFAULT: '#0B1018', panel: '#141C28', track: '#243042' },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        display: ['"Space Grotesk"', 'Inter', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
