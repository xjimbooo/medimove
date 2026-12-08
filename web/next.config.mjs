/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Lets phones on the same Wi-Fi / hotspot load the dev server by the laptop's IP.
  allowedDevOrigins: ["192.168.*.*", "10.*.*.*", "172.16.*.*"],
  // With BACKEND_URL set (e.g. http://localhost:8032), /api/* is forwarded to that server,
  // so the browser only talks to this app and the backend needs no CORS setup.
  async rewrites() {
    const target = process.env.BACKEND_URL;
    return target ? [{ source: "/api/:path*", destination: `${target.replace(/\/$/, "")}/api/:path*` }] : [];
  },
};

export default nextConfig;
