import React, { useRef, useEffect, useState, useCallback } from 'react';

// ─── Layout constants ──────────────────────────────────────────────────
const LABEL_WIDTH = 180;     // left gutter for species names
const RIGHT_PAD = 16;
const TRACK_HEIGHT = 12;     // pixels per species row
// No vertical gap between tracks. Earlier we used TRACK_GAP=2, but in dense
// regions the dark gap stripes appeared brighter than they were due to a
// Mach-band-like contrast effect against the bright green rows, looking like
// stray "white horizontal lines". Rows now touch — separation is conveyed by
// the labels in the gutter and the row's color, which is enough.
const TRACK_GAP = 0;
const AXIS_HEIGHT = 28;
const TOP_PAD = 20;
const BOTTOM_PAD = 16;
const HEATMAP_BASE = '#1a1a1a';

// Color each species by divergence time so the viewer gets a phylogenetic
// sense at a glance. Close mammals are bluish, distant species red.
function speciesColor(mya) {
  // Map log(Mya) in [log(6), log(500)] → hue [220, 0]
  const lo = Math.log(6);
  const hi = Math.log(500);
  const t = Math.min(Math.max((Math.log(Math.max(mya, 1)) - lo) / (hi - lo), 0), 1);
  const hue = 220 - t * 220;
  return hue;
}

export default function ChromosomeBrowser({
  coverageData,
  blocksData,
  viewStart,
  viewEnd,
  onViewChange,
  onBlockClick,
  excludePrimates,
  chromosomeInfo,
  variantMarker,
}) {
  const canvasRef = useRef(null);
  const wrapRef = useRef(null);
  const [canvasWidth, setCanvasWidth] = useState(1200);
  const [hoverInfo, setHoverInfo] = useState(null);
  const [hoverPos, setHoverPos] = useState(null);
  // The block currently under the cursor, if any. We compute this on mousemove
  // and use it for both the highlight rendering and the click handler.
  const [hoveredBlock, setHoveredBlock] = useState(null);

  // Drag state. `dragStartRef.mode` is 'pan' (plain drag) or 'zoom' (shift+drag).
  // In zoom mode we draw a selection rectangle from the click x to the cursor x
  // and zoom the view to that span on mouseup.
  const [dragging, setDragging] = useState(false);
  const dragStartRef = useRef(null);
  const [zoomSelection, setZoomSelection] = useState(null);  // {startX, endX} or null

  // Responsive canvas width: match container width
  useEffect(() => {
    const updateWidth = () => {
      if (wrapRef.current) {
        setCanvasWidth(Math.max(800, wrapRef.current.clientWidth - 4));
      }
    };
    updateWidth();
    window.addEventListener('resize', updateWidth);
    return () => window.removeEventListener('resize', updateWidth);
  }, []);

  // Derived: plot rectangle inside the canvas
  const plotX = LABEL_WIDTH;
  const plotWidth = canvasWidth - plotX - RIGHT_PAD;
  const allSpecies = coverageData ? coverageData.species : [];
  // Filter primates client-side based on the toggle. The backend returns the
  // full set on every endpoint and tags each row with `is_primate` so the
  // toggle flips instantly without a refetch.
  const species = excludePrimates ? allSpecies.filter(s => !s.is_primate) : allSpecies;
  const trackY0 = TOP_PAD + AXIS_HEIGHT + 6;
  const canvasHeight = trackY0 + species.length * (TRACK_HEIGHT + TRACK_GAP) + BOTTOM_PAD;

  // ─── Main render ────────────────────────────────────────────────────
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    // HiDPI support
    const dpr = window.devicePixelRatio || 1;
    canvas.width = canvasWidth * dpr;
    canvas.height = canvasHeight * dpr;
    canvas.style.width = `${canvasWidth}px`;
    canvas.style.height = `${canvasHeight}px`;
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.imageSmoothingEnabled = false;

    // Clear
    ctx.fillStyle = HEATMAP_BASE;
    ctx.fillRect(0, 0, canvasWidth, canvasHeight);

    // Draw axis
    drawAxis(ctx, plotX, plotWidth, TOP_PAD + AXIS_HEIGHT, viewStart, viewEnd);

    if (!coverageData) {
      ctx.fillStyle = '#555';
      ctx.font = '14px system-ui';
      ctx.fillText('loading…', plotX, trackY0 + 20);
      return;
    }

    // If we're zoomed in enough to have individual blocks, draw those as
    // a background layer so you can see block boundaries clearly.
    if (blocksData && blocksData.blocks && (viewEnd - viewStart) <= 100_000) {
      drawBlockOutlines(ctx, blocksData.blocks, viewStart, viewEnd,
                        plotX, plotWidth, trackY0, canvasHeight - BOTTOM_PAD);
    }

    // Draw each species track as a heatmap row
    species.forEach((sp, i) => {
      const y = trackY0 + i * (TRACK_HEIGHT + TRACK_GAP);

      // Label (species name) in left gutter. The reference row (hg38) gets
      // a brighter, bolder label and a distinct gold color so the user can
      // tell at a glance "this is the human reference, not a context species."
      const isRef = sp.assembly === 'hg38';
      ctx.fillStyle = isRef ? '#f5d870' : '#bbb';
      ctx.font = isRef ? 'bold 11px system-ui' : '11px system-ui';
      ctx.textBaseline = 'middle';
      const label = isRef ? 'human (ref)' : `${sp.name} (${sp.mya}M)`;
      ctx.fillText(label, 8, y + TRACK_HEIGHT / 2);

      // Track background — match the canvas base so zero-coverage bins blend
      // into the surround instead of reading as lighter "white" rectangles
      // inside the row. Track separation is conveyed via TRACK_GAP and labels.
      ctx.fillStyle = HEATMAP_BASE;
      ctx.fillRect(plotX, y, plotWidth, TRACK_HEIGHT);

      // Coverage heatmap. If the backend returned per-bin `quality`
      // (quality_proxy = score / (size * n_species)), drive the OPACITY
      // from quality instead of coverage-density. Higher quality → brighter
      // cell, so the user can read the alignment quality at a glance. Bins
      // with zero coverage are still skipped.
      //
      // Negative quality (gap/mismatch dominated blocks) pegs to a dim
      // floor instead of disappearing, so it's still visible that SOMETHING
      // aligned there — it's just junk.
      const cov = sp.coverage;
      const qual = sp.quality;  // may be undefined on older backends
      const binPixelWidth = plotWidth / cov.length;
      // Reference row uses a fixed gold hue; context species cycle on
      // phylogenetic distance via speciesColor.
      const hue = isRef ? 45 : speciesColor(sp.mya);

      // Absolute quality scale: per-bp-per-species ROAST contribution.
      // Empirically, medians across species on a typical chr22 window run
      // 150–320 and the best bins reach ~1100. Setting Q_MAX too low makes
      // everything saturate at full opacity and hides the good-vs-great
      // distinction; too high and good bins look unnecessarily dim. 300 is
      // a decent compromise for the current alignment.
      const Q_MAX = 300;

      for (let b = 0; b < cov.length; b++) {
        const val = cov[b];
        if (val <= 0) continue;
        let alpha;
        if (qual) {
          const q = qual[b];
          // Clip to [0, 1] range, then remap to a visible opacity window.
          const qNorm = Math.max(0, Math.min(1, q / Q_MAX));
          alpha = 0.12 + 0.88 * qNorm;
        } else {
          // Fallback: old coverage-density behavior for legacy responses.
          const maxCov = Math.max(1, ...cov);
          const intensity = val / maxCov;
          alpha = Math.max(0.15, Math.min(1, 0.25 + intensity * 0.75));
        }
        ctx.fillStyle = `hsla(${hue}, 70%, 50%, ${alpha})`;
        ctx.fillRect(
          plotX + b * binPixelWidth,
          y,
          Math.max(binPixelWidth + 0.5, 1),
          TRACK_HEIGHT
        );
      }
    });

    // Vertical cursor line (hover)
    if (hoverPos !== null) {
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.35)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(hoverPos + 0.5, trackY0);
      ctx.lineTo(hoverPos + 0.5, canvasHeight - BOTTOM_PAD);
      ctx.stroke();
    }

    // Zoom-to-selection rectangle (shift+drag). Drawn before the hover highlight
    // so the per-block highlight still sits on top.
    if (zoomSelection) {
      const x1 = Math.min(zoomSelection.startX, zoomSelection.endX);
      const x2 = Math.max(zoomSelection.startX, zoomSelection.endX);
      const w = x2 - x1;
      const yTop = trackY0;
      const yBot = canvasHeight - BOTTOM_PAD;
      ctx.fillStyle = 'rgba(74, 158, 255, 0.18)';
      ctx.fillRect(x1, yTop, w, yBot - yTop);
      ctx.strokeStyle = 'rgba(74, 158, 255, 0.9)';
      ctx.lineWidth = 1.5;
      ctx.strokeRect(x1 + 0.5, yTop + 0.5, w - 1, yBot - yTop - 1);
      const range = viewEnd - viewStart;
      const g1 = viewStart + ((x1 - plotX) / plotWidth) * range;
      const g2 = viewStart + ((x2 - plotX) / plotWidth) * range;
      const span = Math.max(1, Math.round(g2 - g1));
      ctx.fillStyle = 'rgba(74, 158, 255, 0.95)';
      ctx.font = '11px system-ui';
      ctx.textBaseline = 'bottom';
      ctx.fillText(`zoom to ${span.toLocaleString()} bp`, x1 + 4, yTop - 2);
    }

    // Red vertical line at a pinned variant position (set by the VariantPanel).
    // We draw this before the hovered-block highlight so the yellow block box
    // still lands on top — but it's a full-height 2px red line plus a pill
    // label at the top carrying the gene/coord so it reads at any zoom level.
    if (variantMarker && viewStart <= variantMarker.pos && variantMarker.pos <= viewEnd) {
      const xVar = plotX + ((variantMarker.pos - 1 - viewStart) / (viewEnd - viewStart)) * plotWidth;
      // Skip if off-canvas due to float rounding
      if (xVar >= plotX - 1 && xVar <= plotX + plotWidth + 1) {
        const yTop = trackY0 - 4;
        const yBot = canvasHeight - BOTTOM_PAD + 2;
        ctx.strokeStyle = 'rgba(255, 80, 80, 0.95)';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(xVar + 0.5, yTop);
        ctx.lineTo(xVar + 0.5, yBot);
        ctx.stroke();

        // Pill label anchored above the axis line so it's out of the tracks.
        ctx.font = '11px system-ui';
        ctx.textBaseline = 'middle';
        const gene = variantMarker.gene ? `${variantMarker.gene} · ` : '';
        const label = `${gene}${variantMarker.chrom}:${variantMarker.pos.toLocaleString()} ${variantMarker.ref}>${variantMarker.alt}`;
        const textW = ctx.measureText(label).width;
        const padX = 6;
        const pillW = textW + padX * 2;
        const pillH = 16;
        // Clamp horizontally so the pill stays inside the plot area
        let pillX = xVar - pillW / 2;
        pillX = Math.max(plotX, Math.min(plotX + plotWidth - pillW, pillX));
        const pillY = 2;  // near top of canvas, above axis ticks
        ctx.fillStyle = 'rgba(255, 80, 80, 0.95)';
        ctx.fillRect(pillX, pillY, pillW, pillH);
        ctx.fillStyle = '#000';
        ctx.fillText(label, pillX + padX, pillY + pillH / 2 + 0.5);

        // Short tick from the pill down to the line so the anchor is visible
        // even when the pill is horizontally clamped away from the marker.
        ctx.strokeStyle = 'rgba(255, 80, 80, 0.95)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(xVar + 0.5, pillY + pillH);
        ctx.lineTo(xVar + 0.5, trackY0 - 4);
        ctx.stroke();
      }
    }

    // Highlight box around the block currently under the cursor.
    // Drawn last so it sits on top of the heatmap. Spans the full vertical
    // extent of the species rows so the block's start/end edges are obvious.
    if (hoveredBlock) {
      const xLeft = plotX + ((hoveredBlock.start - viewStart) / (viewEnd - viewStart)) * plotWidth;
      const xRight = plotX + ((hoveredBlock.end - viewStart) / (viewEnd - viewStart)) * plotWidth;
      const w = Math.max(2, xRight - xLeft);     // ensure even 1bp blocks are visible
      const yTop = trackY0 - 2;
      const yBottom = canvasHeight - BOTTOM_PAD + 2;
      // Yellow filled overlay (very light) + bright outline
      ctx.fillStyle = 'rgba(255, 220, 80, 0.12)';
      ctx.fillRect(xLeft, yTop, w, yBottom - yTop);
      ctx.strokeStyle = 'rgba(255, 220, 80, 0.95)';
      ctx.lineWidth = 1.5;
      ctx.strokeRect(xLeft + 0.5, yTop + 0.5, w - 1, yBottom - yTop - 1);
      // Caption above the block: "click to inspect"
      ctx.fillStyle = 'rgba(255, 220, 80, 0.95)';
      ctx.font = '11px system-ui';
      ctx.textBaseline = 'bottom';
      const scoreStr = hoveredBlock.score != null
        ? ` · score ${Math.round(hoveredBlock.score).toLocaleString()}`
        : '';
      const caption = `block · ${hoveredBlock.size}bp · ${hoveredBlock.n_species} species${scoreStr} · click to inspect`;
      const captionW = ctx.measureText(caption).width;
      const captionX = Math.max(plotX, Math.min(canvasWidth - RIGHT_PAD - captionW, xLeft));
      ctx.fillText(caption, captionX, yTop - 2);
    }
  }, [coverageData, blocksData, viewStart, viewEnd, canvasWidth, canvasHeight, species, plotWidth, hoverPos, hoveredBlock, zoomSelection, trackY0, variantMarker]);

  // ─── Helpers: screen ↔ genome coordinates ──────────────────────────
  const screenToGenome = useCallback((x) => {
    const frac = (x - plotX) / plotWidth;
    return viewStart + frac * (viewEnd - viewStart);
  }, [plotX, plotWidth, viewStart, viewEnd]);

  const genomeToScreen = useCallback((g) => {
    return plotX + ((g - viewStart) / (viewEnd - viewStart)) * plotWidth;
  }, [plotX, plotWidth, viewStart, viewEnd]);

  // ─── Mouse handlers: hover, wheel-zoom, drag-pan, click ────────────
  const handleMouseMove = (e) => {
    const rect = canvasRef.current.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    if (dragging && dragStartRef.current) {
      if (dragStartRef.current.mode === 'zoom') {
        // Update the selection rectangle, clamping to the plot area
        const clampedX = Math.max(plotX, Math.min(plotX + plotWidth, x));
        setZoomSelection({ startX: dragStartRef.current.x, endX: clampedX });
        return;
      }
      const dx = x - dragStartRef.current.x;
      const range = viewEnd - viewStart;
      const delta = -(dx / plotWidth) * range;
      onViewChange(dragStartRef.current.viewStart + delta,
                   dragStartRef.current.viewEnd + delta);
      return;
    }

    const inPlot = x >= plotX && x <= plotX + plotWidth;
    setHoverPos(inPlot ? x : null);

    // Find the unique alignment block under the cursor (if any).
    // Blocks are non-overlapping in human coordinates, so this is unambiguous.
    let hit = null;
    if (inPlot && blocksData && blocksData.blocks) {
      const g = screenToGenome(x);
      hit = blocksData.blocks.find(b => g >= b.start && g < b.end) || null;
    }
    setHoveredBlock(hit);

    // Identify hovered species row for the tooltip text
    if (inPlot && y >= trackY0) {
      const trackIdx = Math.floor((y - trackY0) / (TRACK_HEIGHT + TRACK_GAP));
      if (trackIdx >= 0 && trackIdx < species.length) {
        const sp = species[trackIdx];
        const g = screenToGenome(x);
        const speciesPresent = hit && hit.species.includes(sp.assembly);
        let info = `${sp.name} (${sp.assembly}, ${sp.mya} Mya) · pos ${Math.floor(g).toLocaleString()}`;
        if (hit) {
          info += ` · block [${hit.start.toLocaleString()}, ${hit.end.toLocaleString()}) `
                 + `${hit.size}bp · ${hit.n_species} species`;
          info += speciesPresent ? ` · ${sp.assembly} ✓` : ` · ${sp.assembly} ✗ (not in this block)`;
        }
        setHoverInfo(info);
        return;
      }
    }
    setHoverInfo(null);
  };

  const handleMouseDown = (e) => {
    const rect = canvasRef.current.getBoundingClientRect();
    const x = e.clientX - rect.left;
    if (x < plotX || x > plotX + plotWidth) return;
    setDragging(true);
    const mode = e.shiftKey ? 'zoom' : 'pan';
    dragStartRef.current = { x, viewStart, viewEnd, mode };
    if (mode === 'zoom') {
      setZoomSelection({ startX: x, endX: x });
    }
  };

  const handleMouseUp = (e) => {
    // Two end-of-drag actions, mutually exclusive:
    //  - tiny dx → click → open the highlighted block
    //  - shift+drag with real dx → zoom into the selected interval
    if (dragging && dragStartRef.current) {
      const rect = canvasRef.current.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const dx = Math.abs(x - dragStartRef.current.x);

      if (dx < 3) {
        if (hoveredBlock && onBlockClick) onBlockClick(hoveredBlock);
      } else if (dragStartRef.current.mode === 'zoom') {
        const clampedX = Math.max(plotX, Math.min(plotX + plotWidth, x));
        const x1 = Math.min(dragStartRef.current.x, clampedX);
        const x2 = Math.max(dragStartRef.current.x, clampedX);
        const range = viewEnd - viewStart;
        const g1 = viewStart + ((x1 - plotX) / plotWidth) * range;
        const g2 = viewStart + ((x2 - plotX) / plotWidth) * range;
        onViewChange(g1, g2);
      }
    }
    setDragging(false);
    setZoomSelection(null);
    dragStartRef.current = null;
  };

  const handleMouseLeave = () => {
    setHoverInfo(null);
    setHoverPos(null);
    setHoveredBlock(null);
    setDragging(false);
    setZoomSelection(null);
    dragStartRef.current = null;
  };

  return (
    <div className="browser" ref={wrapRef}>
      <PanScrollbar
        viewStart={viewStart}
        viewEnd={viewEnd}
        chromosomeInfo={chromosomeInfo}
        onViewChange={onViewChange}
      />
      <canvas
        ref={canvasRef}
        onMouseMove={handleMouseMove}
        onMouseDown={handleMouseDown}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseLeave}
        style={{
          cursor: zoomSelection ? 'crosshair' : (dragging ? 'grabbing' : 'crosshair'),
          display: 'block',
        }}
      />
      {hoverInfo && <div className="hover-info">{hoverInfo}</div>}
      <div className="browser-hint">
        {species.length} {excludePrimates ? 'non-primate ' : ''}species, ordered by divergence time
        (top=closest to human, bottom=most distant).
        Heatmap intensity = alignment block density per bin.
        Drag the heatmap to pan · shift+drag to zoom into a region · drag the scrollbar below to navigate · click a block to inspect.
        {blocksData && ` ${blocksData.total_blocks} individual blocks in view.`}
      </div>
    </div>
  );
}

// Horizontal scrollbar showing the current view as a thumb against the
// chromosome's full aligned range. Built from a div instead of using the
// browser's native scroll machinery so we don't get any momentum/intermediate
// frames during the drag — onViewChange only fires while the mouse is moving,
// and the canvas rerenders on the same React commit, eliminating the
// mid-pan visual artifacts the wheel handler used to produce.
function PanScrollbar({ viewStart, viewEnd, chromosomeInfo, onViewChange }) {
  const trackRef = useRef(null);
  const dragRef = useRef(null);
  const [dragging, setDragging] = useState(false);

  // Derive geometry. When chromosomeInfo isn't loaded yet the values are NaN
  // and we render a disabled bar after the hooks — never branching on hooks.
  const alignedStart = chromosomeInfo?.aligned_start;
  const alignedEnd = chromosomeInfo?.aligned_end;
  const total = (alignedEnd ?? 0) - (alignedStart ?? 0);
  const range = viewEnd - viewStart;
  const leftFrac = total > 0
    ? Math.max(0, Math.min(1, (viewStart - alignedStart) / total))
    : 0;
  const widthFrac = total > 0
    ? Math.max(0, Math.min(1 - leftFrac, range / total))
    : 0;

  // Document-level mousemove/up so the drag survives leaving the thumb
  useEffect(() => {
    if (!dragging) return;
    const onMove = (e) => {
      if (!dragRef.current || !trackRef.current) return;
      const trackWidth = dragRef.current.trackWidth;
      const dxPx = e.clientX - dragRef.current.startClientX;
      const bpPerPx = total / trackWidth;
      const newStart = dragRef.current.startViewStart + dxPx * bpPerPx;
      const clampedStart = Math.max(alignedStart, Math.min(alignedEnd - range, newStart));
      onViewChange(clampedStart, clampedStart + range);
    };
    const onUp = () => {
      setDragging(false);
      dragRef.current = null;
    };
    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onUp);
    return () => {
      document.removeEventListener('mousemove', onMove);
      document.removeEventListener('mouseup', onUp);
    };
  }, [dragging, total, range, alignedStart, alignedEnd, onViewChange]);

  if (!chromosomeInfo) return <div className="pan-scrollbar disabled" />;

  const handleMouseDown = (e) => {
    if (!trackRef.current) return;
    const rect = trackRef.current.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const thumbLeftPx = leftFrac * rect.width;
    const thumbRightPx = thumbLeftPx + widthFrac * rect.width;

    if (x >= thumbLeftPx && x <= thumbRightPx) {
      // Drag the thumb
      setDragging(true);
      dragRef.current = {
        startClientX: e.clientX,
        startViewStart: viewStart,
        trackWidth: rect.width,
      };
    } else {
      // Click outside the thumb → jump so the click position becomes the new center
      const frac = x / rect.width;
      const center = alignedStart + frac * total;
      const newStart = Math.max(alignedStart, Math.min(alignedEnd - range, center - range / 2));
      onViewChange(newStart, newStart + range);
    }
    e.preventDefault();
  };

  return (
    <div
      ref={trackRef}
      className="pan-scrollbar"
      onMouseDown={handleMouseDown}
    >
      <div
        className="pan-scrollbar-thumb"
        style={{
          left: `${leftFrac * 100}%`,
          width: `${widthFrac * 100}%`,
        }}
      />
    </div>
  );
}

// ─── Drawing helpers ──────────────────────────────────────────────────
function drawAxis(ctx, plotX, plotWidth, axisY, viewStart, viewEnd) {
  ctx.strokeStyle = '#444';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(plotX, axisY);
  ctx.lineTo(plotX + plotWidth, axisY);
  ctx.stroke();

  ctx.fillStyle = '#888';
  ctx.font = '11px monospace';
  ctx.textBaseline = 'bottom';

  // Nice tick interval (human-friendly)
  const range = viewEnd - viewStart;
  const targetTicks = 6;
  const rawStep = range / targetTicks;
  const magnitude = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const candidates = [1, 2, 5, 10];
  let step = magnitude;
  for (const c of candidates) {
    if (c * magnitude >= rawStep) { step = c * magnitude; break; }
  }

  const first = Math.ceil(viewStart / step) * step;
  for (let t = first; t <= viewEnd; t += step) {
    const x = plotX + ((t - viewStart) / range) * plotWidth;
    ctx.strokeStyle = '#333';
    ctx.beginPath();
    ctx.moveTo(x + 0.5, axisY - 4);
    ctx.lineTo(x + 0.5, axisY + 4);
    ctx.stroke();
    const label = formatTick(t);
    const w = ctx.measureText(label).width;
    ctx.fillText(label, x - w / 2, axisY - 6);
  }
}

function formatTick(n) {
  if (n >= 1e6) return `${(n / 1e6).toFixed(n % 1e6 === 0 ? 0 : 2)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(0)}k`;
  return `${n}`;
}

function drawBlockOutlines(ctx, blocks, viewStart, viewEnd, plotX, plotWidth, trackY0, trackBottom) {
  // Draw vertical guide lines at every block boundary — gives a clear sense
  // of how indel junctions chop the alignment into fragments.
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.2)';
  ctx.lineWidth = 1;
  for (const b of blocks) {
    const x = plotX + ((b.start - viewStart) / (viewEnd - viewStart)) * plotWidth;
    if (x < plotX || x > plotX + plotWidth) continue;
    ctx.beginPath();
    ctx.moveTo(x + 0.5, trackY0);
    ctx.lineTo(x + 0.5, trackBottom);
    ctx.stroke();
  }
}
