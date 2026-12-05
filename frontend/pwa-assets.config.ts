import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config'

// Erzeugt favicon.ico, pwa-*.png, maskable- und apple-touch-Icon aus public/logo.svg:
//   npm run icons
export default defineConfig({
  headLinkOptions: { preset: '2023' },
  preset: {
    ...minimal2023Preset,
    apple: { ...minimal2023Preset.apple, resizeOptions: { background: '#16a34a' } },
    maskable: { ...minimal2023Preset.maskable, resizeOptions: { background: '#16a34a' } },
  },
  images: ['public/logo.svg'],
})
