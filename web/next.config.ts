import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Rasmlar istalgan hostdan (CDN, backend /media) kelishi mumkin — admin panelda optimizatsiya shart emas.
  images: { unoptimized: true },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
