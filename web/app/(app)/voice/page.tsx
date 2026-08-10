"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Settings, Voice, VoicesResponse } from "@/lib/types";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Spinner,
} from "@/components/ui";

const TEST_PHRASE = "Hi, thanks for calling FlexVoice! How can I help you today?";

export default function VoicePage() {
  const [voices, setVoices] = useState<VoicesResponse | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [stability, setStability] = useState<number>(0.5);
  const [similarity, setSimilarity] = useState<number>(0.75);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const [testing, setTesting] = useState(false);
  const [testMsg, setTestMsg] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [v, s] = await Promise.all([api.getVoices(), api.getSettings()]);
      setVoices(v);
      setSettings(s);
      // Preselect the saved voice, with its params (or sensible defaults).
      const savedVoice = v.voices.find((x) => x.voice_id === s.elevenlabs_voice_id);
      setSelectedId(s.elevenlabs_voice_id || savedVoice?.voice_id || v.voices[0]?.voice_id || null);
      setStability(s.elevenlabs_stability ?? savedVoice?.settings?.stability ?? 0.5);
      setSimilarity(s.elevenlabs_similarity ?? savedVoice?.settings?.similarity_boost ?? 0.75);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load voices");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const selected = useMemo(
    () => voices?.voices.find((v) => v.voice_id === selectedId) ?? null,
    [voices, selectedId]
  );

  const filtered = useMemo(() => {
    if (!voices) return [];
    const q = search.trim().toLowerCase();
    if (!q) return voices.voices;
    return voices.voices.filter((v) =>
      `${v.name} ${Object.values(v.labels ?? {}).join(" ")}`.toLowerCase().includes(q)
    );
  }, [voices, search]);

  function selectVoice(voice: Voice) {
    setSelectedId(voice.voice_id);
    if (voice.settings?.stability != null) setStability(voice.settings.stability);
    if (voice.settings?.similarity_boost != null) setSimilarity(voice.settings.similarity_boost);
    setSavedMsg(null);
    setTestMsg(null);
  }

  async function saveVoice() {
    if (!selected) return;
    setSaving(true);
    setSavedMsg(null);
    try {
      const updated = await api.updateSettings({
        elevenlabs_voice_id: selected.voice_id,
        elevenlabs_voice_name: selected.name ?? undefined,
        elevenlabs_stability: stability,
        elevenlabs_similarity: similarity,
      });
      setSettings(updated);
      setSavedMsg(`Saved — the agent now speaks as "${selected.name}".`);
      window.setTimeout(() => setSavedMsg(null), 4000);
    } catch (err) {
      setSavedMsg(err instanceof ApiError ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function testVoice() {
    if (!selected) return;
    setTesting(true);
    setTestMsg(null);
    try {
      const blob = await api.synthesize({
        text: TEST_PHRASE,
        voice_id: selected.voice_id,
        model_id: settings?.elevenlabs_model ?? undefined,
        stability,
        similarity_boost: similarity,
      });
      const url = URL.createObjectURL(blob);
      if (audioRef.current) {
        audioRef.current.src = url;
        await audioRef.current.play();
      }
      setTestMsg("Playing…");
    } catch (err) {
      setTestMsg(err instanceof ApiError ? err.message : "Synthesis failed");
    } finally {
      setTesting(false);
    }
  }

  if (loading) return <Spinner label="Loading voices…" />;
  if (error) return <ErrorBanner message={error} />;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">Voice</h1>
        <p className="mt-1 text-sm text-slate-500">
          Pick the agent&apos;s voice, tune its personality, and preview it live.
        </p>
      </header>

      {voices?.message ? (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          {voices.message}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        {/* Voice library */}
        <Card className="lg:col-span-3">
          <CardHeader
            title="Voice library"
            subtitle={`${voices?.voices.length ?? 0} voices available`}
            action={
              <Input
                placeholder="Search voices…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-52"
              />
            }
          />
          {filtered.length === 0 ? (
            <EmptyState title="No voices found" description="Try a different search, or configure ELEVENLABS_API_KEY." />
          ) : (
            <ul className="max-h-[28rem] divide-y divide-slate-100 overflow-y-auto">
              {filtered.map((voice) => {
                const active = voice.voice_id === selectedId;
                return (
                  <li key={voice.voice_id}>
                    <button
                      onClick={() => selectVoice(voice)}
                      className={`flex w-full items-center gap-4 px-6 py-4 text-left transition-colors ${
                        active ? "bg-brand-50" : "hover:bg-slate-50"
                      }`}
                    >
                      <span
                        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                          active
                            ? "bg-brand-600 text-white"
                            : "bg-slate-200 text-slate-600"
                        }`}
                      >
                        {(voice.name ?? "?").slice(0, 2).toUpperCase()}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium text-slate-900">
                          {voice.name}
                        </span>
                        <span className="block truncate text-xs text-slate-500">
                          {Object.values(voice.labels ?? {}).join(" · ") || "No labels"}
                        </span>
                      </span>
                      {voice.preview_url ? (
                        <span
                          onClick={(e) => e.stopPropagation()}
                          className="shrink-0"
                        >
                          <audio
                            controls
                            preload="none"
                            src={voice.preview_url}
                            className="h-9 w-36"
                          />
                        </span>
                      ) : null}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        {/* Selected voice panel */}
        <Card className="lg:col-span-2">
          <CardHeader
            title={selected ? selected.name ?? "Selected voice" : "Select a voice"}
            subtitle={selected ? `ID: ${selected.voice_id}` : "Pick one from the library"}
          />
          <div className="space-y-6 px-6 py-5">
            {savedMsg ? (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
                {savedMsg}
              </div>
            ) : null}

            {selected?.preview_url ? (
              <audio controls preload="none" src={selected.preview_url} className="w-full" />
            ) : null}

            <div className="space-y-5">
              <Field
                label="Stability"
                hint="How consistent the voice sounds. Lower values feel more expressive."
              >
                <div className="flex items-center gap-3">
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.05}
                    value={stability}
                    onChange={(e) => setStability(Number(e.target.value))}
                    className="h-2 flex-1 cursor-pointer accent-brand-600"
                  />
                  <span className="w-12 text-right text-sm font-medium text-slate-700">
                    {stability.toFixed(2)}
                  </span>
                </div>
              </Field>

              <Field
                label="Similarity"
                hint="How closely the output matches the original voice. Too high can feel robotic."
              >
                <div className="flex items-center gap-3">
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.05}
                    value={similarity}
                    onChange={(e) => setSimilarity(Number(e.target.value))}
                    className="h-2 flex-1 cursor-pointer accent-brand-600"
                  />
                  <span className="w-12 text-right text-sm font-medium text-slate-700">
                    {similarity.toFixed(2)}
                  </span>
                </div>
              </Field>
            </div>

            <div className="space-y-2 border-t border-slate-100 pt-5">
              <Button onClick={testVoice} loading={testing} className="w-full" variant="secondary">
                <SpeakerIcon />
                Preview this voice
              </Button>
              <Button onClick={saveVoice} loading={saving} className="w-full" disabled={!selected}>
                Save as agent voice
              </Button>
            </div>

            {testMsg ? <p className="text-center text-xs text-slate-500">{testMsg}</p> : null}
            {voices?.message && !voices.voices.length ? (
              <p className="text-xs text-slate-400">
                Add an ElevenLabs API key to unlock the library and previews.
              </p>
            ) : null}
          </div>
        </Card>
      </div>

      <audio ref={audioRef} className="hidden" />
    </div>
  );
}

function SpeakerIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-4 w-4">
      <path d="M11 5 6 9H2v6h4l5 4V5Z" strokeLinejoin="round" />
      <path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13" strokeLinecap="round" />
    </svg>
  );
}
