// Pusula Notlar (demo) - Launch Check için KASITLI hatalar içerir. Tüm anahtarlar sahtedir.
const config = {
  apiBase: "http://localhost:8787/api",
  stagingApi: "https://staging-api.pusulanotlar-demo.test/v1",
  supabaseUrl: "https://pusulanotlar0x7k.supabase.co",
  supabaseAnonKey: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InB1c3VsYW5vdGxhcjB4N2siLCJyb2xlIjoiYW5vbiIsImlhdCI6MTc2NDMwMDAwMCwiZXhwIjoyMDc5ODc2MDAwfQ.VxDG5LtIF6Pe27JXgP04YdNenTisb2TYpxMgUKeT1Kk",
  supabaseServiceKey: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InB1c3VsYW5vdGxhcjB4N2siLCJyb2xlIjoic2VydmljZV9yb2xlIiwiaWF0IjoxNzY0MzAwMDAwLCJleHAiOjIwNzk4NzYwMDB9.SVu-8B1W4CN9ZFkEsqU8ajp_2TYozn12psYaw0e5dOg",
  openaiKey: "sk-proj-8TtlKVUVBMZc6pYeqh4lB1G1uYmgC95PusCuIEraIY3GiLLO",
};

// Basit bir istemci taklidi: tablo ve bucket adları koddan okunabiliyor
const supabase = { from: (t) => t, storage: { from: (b) => b } };
export const tables = [supabase.from("notes"), supabase.from("profiles"), supabase.storage.from("avatars")];

async function loadNotes() {
  const res = await fetch("/api/notes?user=42");
  const notes = await res.json();
  document.querySelector("#note-count")?.replaceChildren(String(notes.length));
}
loadNotes();

// Kasıtlı çalışma zamanı hatası: analitik nesnesi tanımlı değil
window.analytics.track("page_view", { api: config.apiBase });
//# sourceMappingURL=app-7c2e91.js.map
