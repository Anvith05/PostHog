import { createClient } from "@supabase/supabase-js";

// Browser client using the *publishable/anon* key only (safe + public by design).
// Row Level Security on yt_projects / yt_videos governs access. The service-role
// key is never used or shipped in this web app.
const url = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";

export const supabase = url && key ? createClient(url, key) : null;
export const dbConnected = Boolean(supabase);
export const BUCKET = "yt-renders";

export function publicVideoUrl(storagePath) {
  if (!url || !storagePath) return "";
  return `${url}/storage/v1/object/public/${BUCKET}/${storagePath}`;
}

export async function saveVideoToCloud({ blob, title, niche, mode, voice, durationSec, project, ext = "mp4" }) {
  if (!supabase) throw new Error("Database not connected in this environment.");
  const path = `${crypto.randomUUID()}.${ext}`;
  const { error: upErr } = await supabase.storage.from(BUCKET).upload(path, blob, {
    contentType: blob.type || (ext === "webm" ? "video/webm" : "video/mp4"), cacheControl: "3600", upsert: false,
  });
  if (upErr) throw upErr;
  let projectId = null;
  if (project) {
    const { data } = await supabase.from("yt_projects").insert([{
      topic: project.topic, title: project.title, niche, mode, voice,
      script: { scenes: project.scenes },
    }]).select("id").single();
    projectId = data?.id || null;
  }
  const { data, error } = await supabase.from("yt_videos").insert([{
    project_id: projectId, title, niche, mode, voice, status: "ready",
    storage_path: path, size_bytes: blob.size, duration_sec: durationSec || 0,
  }]).select().single();
  if (error) throw error;
  return { ...data, url: publicVideoUrl(path) };
}

export async function listVideos() {
  if (!supabase) return [];
  const { data, error } = await supabase.from("yt_videos")
    .select("*").order("created_at", { ascending: false }).limit(60);
  if (error) throw error;
  return (data || []).map((v) => ({ ...v, url: publicVideoUrl(v.storage_path) }));
}

export async function deleteVideo(video) {
  if (!supabase) return;
  if (video.storage_path) await supabase.storage.from(BUCKET).remove([video.storage_path]);
  await supabase.from("yt_videos").delete().eq("id", video.id);
}
