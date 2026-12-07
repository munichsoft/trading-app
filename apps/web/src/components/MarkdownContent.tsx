"use client";

import type { ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import type { Components } from "react-markdown";
import remarkGfm from "remark-gfm";

const MARKDOWN_COMPONENTS: Components = {
  h1: ({ children }) => (
    <h1 className="mb-3 mt-4 text-lg font-bold tracking-tight text-white first:mt-0">{children}</h1>
  ),
  h2: ({ children }) => (
    <h2 className="mb-2.5 mt-4 text-base font-semibold tracking-tight text-sky-200 first:mt-0">
      {children}
    </h2>
  ),
  h3: ({ children }) => (
    <h3 className="mb-2 mt-3.5 text-sm font-semibold tracking-tight text-sky-300 first:mt-0">
      {children}
    </h3>
  ),
  p: ({ children }) => <p className="mb-2.5 leading-relaxed text-slate-200 last:mb-0">{children}</p>,
  ul: ({ children }) => (
    <ul className="mb-3 ml-5 list-disc space-y-1.5 text-slate-200 marker:text-sky-400 last:mb-0">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="mb-3 ml-5 list-decimal space-y-2 text-slate-200 marker:font-semibold marker:text-sky-300 last:mb-0">
      {children}
    </ol>
  ),
  li: ({ children }) => <li className="leading-relaxed">{children}</li>,
  strong: ({ children }) => <strong className="font-semibold text-white">{children}</strong>,
  em: ({ children }) => <em className="text-slate-400 italic">{children}</em>,
  hr: () => <hr className="my-4 border-white/10" />,
  blockquote: ({ children }) => (
    <blockquote className="my-3 border-l-2 border-sky-400/60 bg-sky-500/5 py-1.5 pl-3.5 text-xs text-slate-300">
      {children}
    </blockquote>
  ),
  a: ({ href, children }) => (
    <a
      href={href ?? "#"}
      target="_blank"
      rel="noreferrer"
      className="font-medium text-sky-300 underline decoration-sky-400/40 underline-offset-2 transition hover:text-sky-200"
    >
      {children}
    </a>
  ),
  code: ({ className, children }) => {
    const isBlock = Boolean(className);
    if (isBlock) {
      return (
        <code className="block overflow-x-auto rounded-xl border border-white/10 bg-black/40 p-3 font-mono text-xs text-slate-200">
          {children}
        </code>
      );
    }
    return (
      <code className="rounded-md bg-white/10 px-1.5 py-0.5 font-mono text-[12px] text-teal-200">
        {children}
      </code>
    );
  },
  pre: ({ children }) => <pre className="my-3 overflow-x-auto">{children}</pre>,
  table: ({ children }) => (
    <div className="my-3 overflow-x-auto rounded-xl border border-white/10 bg-slate-950/50">
      <table className="w-full border-collapse text-left text-xs">{children}</table>
    </div>
  ),
  thead: ({ children }) => <thead className="bg-white/5 text-slate-300">{children}</thead>,
  th: ({ children }) => (
    <th className="border-b border-white/10 px-3 py-2 font-semibold">{children}</th>
  ),
  td: ({ children }) => (
    <td className="border-b border-white/5 px-3 py-2 text-slate-200">{children}</td>
  ),
};

export function MarkdownContent({ content }: { content: string }): ReactNode {
  return (
    <div className="text-[13.5px] leading-relaxed">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
        {content}
      </ReactMarkdown>
    </div>
  );
}
