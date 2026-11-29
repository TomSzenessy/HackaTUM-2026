import React, { useLayoutEffect, useRef, useState } from "react";
import { continueRender, delayRender } from "remotion";
import { C, PIXELS, SANS } from "./theme";

/** The page's wordmark ("check" in ink, "GPT" in blue), drawn exactly where the dots assemble it. */
export const Wordmark: React.FC<{ opacity: number; dy?: number }> = ({ opacity, dy = 0 }) => {
  const ref = useRef<HTMLCanvasElement>(null);
  const [handle] = useState(() => delayRender("wordmark"));
  useLayoutEffect(() => {
    document.fonts.load("800 300px Inter").then(() => {
      const ctx = ref.current!.getContext("2d")!;
      ctx.setTransform(PIXELS, 0, 0, PIXELS, 0, 0);
      ctx.clearRect(0, 0, 1920, 1080);
      ctx.font = "800 300px Inter";
      (ctx as unknown as { letterSpacing: string }).letterSpacing = "-9px";
      const left = 960 - ctx.measureText("checkGPT").width / 2;
      ctx.fillStyle = C.ink;
      ctx.fillText("check", left, 560);
      ctx.fillStyle = C.accent;
      ctx.fillText("GPT", left + ctx.measureText("check").width, 560);
      continueRender(handle);
    });
  }, [handle]);
  return <canvas ref={ref} width={1920 * PIXELS} height={1080 * PIXELS} style={{ width: 1920, height: 1080, position: "absolute", inset: 0, opacity, transform: `translateY(${dy}px)` }} />;
};

export const SmallMark: React.FC<{ size?: number; style?: React.CSSProperties }> = ({ size = 32, style }) => (
  <div style={{ fontFamily: SANS, fontWeight: 800, fontSize: size, letterSpacing: "-0.03em", color: C.ink, ...style }}>
    check<span style={{ color: C.accent }}>GPT</span>
  </div>
);
