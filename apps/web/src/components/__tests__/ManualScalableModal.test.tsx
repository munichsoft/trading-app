import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ManualScalableModal } from "../ManualScalableModal";

describe("ManualScalableModal", () => {
  it("renders nothing when closed and renders the 2-step Loopback PKCE wizard when open", () => {
    const closedHtml = renderToStaticMarkup(
      <ManualScalableModal open={false} onClose={() => undefined} onConnected={() => undefined} />,
    );
    expect(closedHtml).toBe("");

    const openHtml = renderToStaticMarkup(
      <ManualScalableModal open={true} onClose={() => undefined} onConnected={() => undefined} />,
    );
    expect(openHtml).toContain("Connect Scalable Capital (Loopback PKCE)");
    expect(openHtml).toContain("Step 1 · Authorize in Scalable Capital");
    expect(openHtml).toContain("Step 2 · Paste Redirected Localhost URL");
    expect(openHtml).toContain("Complete Connection");
  });
});
