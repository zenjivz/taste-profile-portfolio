import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));

/** Keep the build rooted in the isolated demo project. */
const nextConfig = {
  outputFileTracingRoot: here,
  poweredByHeader: false,
  async headers() {
    return [{ source: '/:path*', headers: [
      { key: 'Referrer-Policy', value: 'no-referrer' },
      { key: 'X-Content-Type-Options', value: 'nosniff' },
    ] }];
  },
  async redirects() {
    const previous = {
      'clamshell-coffee-shelf': 'DdE0oJTJWb1', 'metal-finishes': 'Detk8pZASU9',
      'collateral-at-night': 'De4_vgBSNiT', 'bruno-magli-lace-ups': 'DY5pm5tzRo5',
      'paris-travel-caption': 'DdVVSnkM5wa', 'iceland-trip-for-two': 'DcZgAtspc3m',
      'photo-edit-without-ai': 'DecDEEUzL6e', 'sunrise-in-patagonia': 'Ddj0i8opT1R',
      'ai-and-senior-design': 'DfGCFq_KBl7',
    };
    return [
      { source: '/index.html', destination: '/', permanent: false },
      { source: '/collection', destination: '/digest', permanent: false },
      { source: '/collection/index.html', destination: '/digest', permanent: false },
      { source: '/search/index.html', destination: '/search', permanent: false },
      { source: '/graph/index.html', destination: '/graph', permanent: false },
      ...Object.entries(previous).flatMap(([slug, shortcode]) => ['', '/index.html'].map((suffix) => ({
        source: `/reel/${slug}${suffix}`, destination: `/reel/${shortcode}`, permanent: false,
      }))),
    ];
  },
};

export default nextConfig;
