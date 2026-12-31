/** @type {import('next').NextConfig} */
const nextConfig = {
  // ESM/TS voice + ffmpeg packages work best transpiled by Next on the server bundle
  transpilePackages: ["@bestcodes/edge-tts", "@ffmpeg/ffmpeg", "@ffmpeg/util"],
};
export default nextConfig;
