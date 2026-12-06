/** @type {import('next').NextConfig} */
const apiUrl = process.env.NATURAX_API_URL || "http://127.0.0.1:8000";

const nextConfig = {
  allowedDevOrigins: [
    "localhost",
    "127.0.0.1",
    "*.agent37.app",
    "90kau7dtdg-3000.agent37.app",
    "*.freebuff.site",
  ],
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
