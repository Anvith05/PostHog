import "./globals.css";

export const metadata = {
  title: "yt-autopilot studio — free YouTube video maker",
  description: "Topic → script → neural voiceover → edited MP4 with captions & thumbnails. Free, open-source, saves to your library in Supabase.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
