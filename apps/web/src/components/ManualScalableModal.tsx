"use client";

import type { FormEvent, ReactNode } from "react";
import { useEffect, useState } from "react";
import { ExternalLink, Link2, ShieldAlert, X } from "lucide-react";

import { completeManualScalableAuth, startManualScalableAuth } from "@/lib/chatClient";
import type { ScalableStatus } from "@/lib/types";

const DEFAULT_LOOPBACK_REDIRECT_URI = "http://localhost:34917/callback";

interface ManualScalableModalProps {
  open: boolean;
  onClose: () => void;
  onConnected: (status: ScalableStatus) => void;
}

export function ManualScalableModal({
  open,
  onClose,
  onConnected,
}: ManualScalableModalProps): ReactNode {
  const [authorizeUrl, setAuthorizeUrl] = useState<string | null>(null);
  const [redirectUri, setRedirectUri] = useState<string>(DEFAULT_LOOPBACK_REDIRECT_URI);
  const [starting, setStarting] = useState<boolean>(false);
  const [callbackUrl, setCallbackUrl] = useState<string>("");
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  async function loadAuthorizeUrl(): Promise<void> {
    setError(null);
    setCallbackUrl("");
    setAuthorizeUrl(null);
    setStarting(true);
    try {
      const res = await startManualScalableAuth();
      if (res.ok) {
        setAuthorizeUrl(res.data.authorize_url);
        setRedirectUri(res.data.redirect_uri);
      } else {
        setError(res.error);
      }
    } finally {
      setStarting(false);
    }
  }

  useEffect(() => {
    if (!open) {
      return;
    }
    void loadAuthorizeUrl();
  }, [open]);

  if (!open) {
    return null;
  }

  async function handleSubmit(e: FormEvent<HTMLFormElement>): Promise<void> {
    e.preventDefault();
    const trimmed = callbackUrl.trim();
    if (!trimmed) {
      setError(`Paste the full redirected ${redirectUri}?code=... URL from your browser address bar.`);
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await completeManualScalableAuth(trimmed);
      if (!res.ok) {
        setError(res.error);
        return;
      }
      setCallbackUrl("");
      setAuthorizeUrl(null);
      onConnected(res.data);
      onClose();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-label="Connect Scalable Capital Loopback PKCE"
      className="mb-3 shrink-0 rounded-2xl border border-sky-400/35 bg-slate-900/95 p-4 text-xs text-slate-200 shadow-lg"
    >
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-1.5 text-sm font-semibold text-sky-200">
            <Link2 className="h-4 w-4 text-sky-400" />
            Connect Scalable Capital (Loopback PKCE)
          </h2>
          <p className="mt-1 text-slate-400">
            Scalable&apos;s OAuth allowlist restricts hosted web callback URLs. Sign in via the
            loopback flow and paste back the redirected localhost URL.
          </p>
        </div>
        <button
          type="button"
          aria-label="Close manual Scalable connect"
          onClick={onClose}
          className="rounded-lg border border-white/10 bg-white/5 p-1 text-slate-300 transition hover:bg-white/10"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-xl border border-white/10 bg-white/5 p-3">
          <div className="mb-1.5 font-semibold text-slate-100">
            Step 1 · Authorize in Scalable Capital
          </div>
          {starting ? (
            <p className="text-slate-400">Preparing authorization link...</p>
          ) : authorizeUrl ? (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <a
                  href={authorizeUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-sky-500 to-teal-400 px-3 py-1.5 font-semibold text-slate-950 shadow transition hover:opacity-90"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Open Scalable Capital Login
                </a>
                <button
                  type="button"
                  onClick={() => {
                    void loadAuthorizeUrl();
                  }}
                  className="rounded-xl border border-white/15 bg-white/5 px-2.5 py-1.5 text-[11px] text-slate-300 transition hover:bg-white/10"
                >
                  Refresh Link
                </button>
              </div>
              <p className="text-[11px] leading-relaxed text-slate-400">
                After approving access, your browser redirects to{" "}
                <code className="rounded bg-black/40 px-1 py-0.5 text-sky-200">
                  {redirectUri}?code=...
                </code>{" "}
                (&ldquo;This site can&apos;t be reached&rdquo; is expected). Copy the full URL from
                that tab&apos;s address bar.
              </p>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => {
                void loadAuthorizeUrl();
              }}
              className="rounded-xl border border-sky-400/40 bg-sky-500/15 px-3 py-1.5 font-semibold text-sky-200 transition hover:bg-sky-500/25"
            >
              Generate Login Link
            </button>
          )}
        </div>

        <form
          onSubmit={(e) => {
            void handleSubmit(e);
          }}
          className="rounded-xl border border-white/10 bg-white/5 p-3"
        >
          <label htmlFor="manual-callback-url" className="mb-1.5 block font-semibold text-slate-100">
            Step 2 · Paste Redirected Localhost URL
          </label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              id="manual-callback-url"
              type="text"
              value={callbackUrl}
              onChange={(e) => setCallbackUrl(e.target.value)}
              placeholder={`${redirectUri}?code=...&state=...`}
              disabled={submitting}
              className="min-w-0 flex-1 rounded-xl border border-white/15 bg-slate-950/70 px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-sky-400 focus:outline-none"
            />
            <button
              type="submit"
              disabled={submitting || !callbackUrl.trim()}
              className="inline-flex shrink-0 items-center justify-center rounded-xl bg-emerald-400 px-3 py-1.5 font-semibold text-slate-950 transition hover:bg-emerald-300 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? "Connecting..." : "Complete Connection"}
            </button>
          </div>
        </form>
      </div>

      {error ? (
        <div className="mt-3 flex items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-500/15 px-3 py-2 text-rose-200">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      ) : null}
    </section>
  );
}
