import React, { useEffect, useRef } from 'react';

/**
 * EduPass-inspired Himalayan mountain, sky, animated clouds, and subtle
 * cursor-following ambient light backdrop.
 *
 * Performance & accessibility guarantees:
 * - Pure SVG + CSS transforms (zero canvas loops, zero heavy JS timers).
 * - Cursor ambient light uses requestAnimationFrame + CSS custom properties,
 *   disabled on coarse pointers (touch) and when prefers-reduced-motion is active.
 * - Pointer-events: none and aria-hidden: true so it never interferes with UI.
 */
export default function EduPassBackdrop(): React.ReactElement {
  const lightRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = lightRef.current;
    if (!el) return;

    const prefersReduced =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const isCoarsePointer =
      typeof window !== 'undefined' &&
      window.matchMedia('(pointer: coarse)').matches;

    if (prefersReduced || isCoarsePointer) {
      return;
    }

    let rafId = 0;
    let targetX = window.innerWidth * 0.5;
    let targetY = window.innerHeight * 0.35;
    let currentX = targetX;
    let currentY = targetY;
    let active = false;

    const animate = () => {
      currentX += (targetX - currentX) * 0.1;
      currentY += (targetY - currentY) * 0.1;
      el.style.transform = `translate3d(${currentX - 220}px, ${currentY - 220}px, 0)`;

      if (Math.abs(targetX - currentX) > 0.5 || Math.abs(targetY - currentY) > 0.5) {
        rafId = window.requestAnimationFrame(animate);
      } else {
        rafId = 0;
      }
    };

    const handlePointerMove = (e: PointerEvent) => {
      targetX = e.clientX;
      targetY = e.clientY;
      if (!active) {
        active = true;
        el.style.opacity = '1';
      }
      if (!rafId) {
        rafId = window.requestAnimationFrame(animate);
      }
    };

    const handlePointerLeave = () => {
      active = false;
      el.style.opacity = '0';
    };

    window.addEventListener('pointermove', handlePointerMove, { passive: true });
    document.addEventListener('pointerleave', handlePointerLeave);

    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      document.removeEventListener('pointerleave', handlePointerLeave);
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, []);

  return (
    <div className="ep-backdrop" aria-hidden="true">
      {/* Sky gradient & subtle atmospheric sun glow */}
      <div className="ep-sky-glow ep-sky-glow--sun" />
      <div className="ep-sky-glow ep-sky-glow--horizon" />

      {/* Smooth cursor-following ambient light */}
      <div ref={lightRef} className="ep-cursor-light" />

      {/* Subtle drifting cloud layers */}
      <div className="ep-clouds ep-clouds--far">
        <svg viewBox="0 0 1600 320" preserveAspectRatio="none" className="ep-clouds__svg">
          <defs>
            <linearGradient id="epCloudGradFar" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--ep-cloud-top)" stopOpacity="0.88" />
              <stop offset="100%" stopColor="var(--ep-cloud-bottom)" stopOpacity="0.08" />
            </linearGradient>
          </defs>
          <path
            fill="url(#epCloudGradFar)"
            d="M0,180 C120,120 220,125 320,165 C400,105 540,95 650,155 C760,115 890,120 1010,165 C1130,100 1280,105 1390,160 C1470,130 1545,135 1600,170 L1600,320 L0,320 Z"
          />
        </svg>
      </div>

      <div className="ep-clouds ep-clouds--near">
        <svg viewBox="0 0 1600 280" preserveAspectRatio="none" className="ep-clouds__svg">
          <defs>
            <linearGradient id="epCloudGradNear" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--ep-cloud-top)" stopOpacity="0.65" />
              <stop offset="100%" stopColor="var(--ep-cloud-bottom)" stopOpacity="0" />
            </linearGradient>
          </defs>
          <path
            fill="url(#epCloudGradNear)"
            d="M0,200 C160,150 280,145 420,185 C530,130 690,135 820,180 C950,140 1090,145 1230,185 C1360,145 1480,150 1600,190 L1600,280 L0,280 Z"
          />
        </svg>
      </div>

      {/* Layered Himalayan mountain silhouettes */}
      <div className="ep-mountains">
        <svg
          viewBox="0 0 1440 420"
          preserveAspectRatio="xMidYMax slice"
          className="ep-mountains__svg"
        >
          <defs>
            <linearGradient id="epMtnFar" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--ep-mtn-far-top)" />
              <stop offset="100%" stopColor="var(--ep-mtn-far-bottom)" />
            </linearGradient>
            <linearGradient id="epMtnMid" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--ep-mtn-mid-top)" />
              <stop offset="100%" stopColor="var(--ep-mtn-mid-bottom)" />
            </linearGradient>
            <linearGradient id="epMtnSnow" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="var(--ep-mtn-snow-top)" stopOpacity="0.92" />
              <stop offset="100%" stopColor="var(--ep-mtn-snow-bottom)" stopOpacity="0.22" />
            </linearGradient>
            <linearGradient id="epMtnNear" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--ep-mtn-near-top)" />
              <stop offset="100%" stopColor="var(--ep-mtn-near-bottom)" />
            </linearGradient>
          </defs>

          {/* Far misty Himalayan ridge */}
          <path
            fill="url(#epMtnFar)"
            d="M0,305 L110,238 L215,265 L340,178 L465,236 L585,154 L710,224 L845,136 L985,212 L1115,160 L1255,228 L1365,186 L1440,220 L1440,420 L0,420 Z"
          />

          {/* Mid-ground alpine peaks */}
          <path
            fill="url(#epMtnMid)"
            d="M0,330 L95,268 L225,310 L375,204 L515,286 L675,182 L810,262 L955,190 L1095,268 L1245,214 L1375,274 L1440,248 L1440,420 L0,420 Z"
          />

          {/* Subtle sunlit snow highlights on main peaks */}
          <path
            fill="url(#epMtnSnow)"
            d="M375,204 L428,236 L396,242 L374,230 L345,246 Z M675,182 L732,222 L696,228 L672,212 L642,232 Z M955,190 L1006,226 L975,232 L952,218 L924,235 Z M845,136 L888,166 L860,170 L842,158 L818,172 Z"
          />

          {/* Soft valley mist above foreground ridge */}
          <rect x="0" y="295" width="1440" height="125" fill="url(#epCloudGradNear)" opacity="0.55" />

          {/* Foreground blue mountain range */}
          <path
            fill="url(#epMtnNear)"
            d="M0,362 L145,304 L290,348 L460,282 L630,344 L795,292 L975,352 L1145,296 L1315,342 L1440,312 L1440,420 L0,420 Z"
          />
        </svg>
      </div>
    </div>
  );
}
