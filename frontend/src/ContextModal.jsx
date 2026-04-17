import React, { useEffect, useState, useMemo } from 'react';
import * as api from './api.js';

// Modal that constructs and visualizes the "evolutionary context prompt"
// our WGA-ICL scorer feeds Evo2 at inference time:
//   1. Take the 8192bp human window around a variant.
//   2. Pull every aligned block in that window from the parquet.
//   3. Run the same adaptive-stratified species selection the scorer uses
//      over the species that actually have coverage here.
//   4. For each selected species, concatenate all its fragments (gaps
//      stripped), preserving block boundaries as visible separators.
//   5. Show the human reference window at the bottom with the variant
//      position highlighted.
//
// This exposes the exact construction the model sees so the user can tell
// how the context is being assembled.

// Fallback window used only if the parent doesn't pass one in. The real
// source of truth lives in App.jsx (the `contextWindow` dropdown in Controls).
const FALLBACK_WINDOW = 8192;

// Wrap a base string into `width`-character rows with 1-based position
// counters on the left and optionally a highlighted column. Used for the
// human reference at the bottom of the modal.
function SequenceRows({ seq, start, highlightOffset = -1, width = 80 }) {
  const rows = [];
  for (let i = 0; i < seq.length; i += width) {
    const chunk = seq.slice(i, i + width);
    const rowStart = start + i;  // 1-based
    const highlightLocal = (highlightOffset >= i && highlightOffset < i + width)
      ? highlightOffset - i
      : -1;
    rows.push(
      <div key={i} className="seq-row">
        <span className="seq-pos">{rowStart.toLocaleString()}</span>
        <span className="seq-bases">
          {highlightLocal < 0 ? chunk : (
            <>
              {chunk.slice(0, highlightLocal)}
              <span className="variant-base">{chunk[highlightLocal]}</span>
              {chunk.slice(highlightLocal + 1)}
            </>
          )}
        </span>
      </div>
    );
  }
  return <div className="seq-body">{rows}</div>;
}

// One species row in the context prompt. Renders each fragment as its own
// span with a vertical bar separator between fragments so block boundaries
// are visually obvious. Fragments are color-cycled so adjacent blocks read
// as distinct even when abutting.
function SpeciesContextRow({ species }) {
  const [expanded, setExpanded] = useState(false);

  // Alternating fragment colors. Chosen with enough separation that
  // adjacent short fragments still read as distinct, but subtle enough
  // not to compete with the separator pipe.
  const fragColors = ['#c4e8c4', '#8fc8f0'];

  return (
    <div className="ctx-species-row">
      <div className="ctx-species-header">
        <div className="ctx-species-title">
          <strong>{species.name}</strong>
          <span className="mono-dim">{species.assembly}</span>
          <span className="ctx-mya">{species.mya} Mya</span>
        </div>
        <div className="ctx-species-stats">
          <span>
            <strong>{species.total_bp.toLocaleString()}</strong> bp
            {species.total_bp_before_filter != null && species.total_bp_before_filter !== species.total_bp && (
              <span className="ctx-filter-delta"> / {species.total_bp_before_filter.toLocaleString()}</span>
            )}
          </span>
          <span>
            {species.n_fragments.toLocaleString()} frags
            {species.n_fragments_before_filter != null && species.n_fragments_before_filter !== species.n_fragments && (
              <span className="ctx-filter-delta"> / {species.n_fragments_before_filter.toLocaleString()}</span>
            )}
          </span>
          <button
            className="ctx-toggle"
            onClick={() => setExpanded(e => !e)}
            title={expanded ? 'Collapse sequence' : 'Expand sequence'}
          >
            {expanded ? '−' : '+'}
          </button>
        </div>
      </div>
      {expanded && (
        <div className="ctx-species-seq">
          {species.fragments.length === 0 ? (
            <span className="empty-frags">no fragments in window</span>
          ) : (
            species.fragments.map((f, i) => {
              const color = fragColors[i % fragColors.length];
              const tip = `human ${f.human_start.toLocaleString()}–${f.human_end.toLocaleString()} · ${f.length}bp`
                + (f.strand ? ` · strand ${f.strand}` : '')
                + (f.species_chrom != null && f.species_start != null
                    ? ` · src ${f.species_chrom}:${f.species_start.toLocaleString()}–${f.species_end.toLocaleString()}`
                    : '');
              return (
                <React.Fragment key={i}>
                  {i > 0 && <span className="ctx-frag-sep" title="block boundary">|</span>}
                  <span className="ctx-frag" title={tip} style={{ color }}>{f.seq}</span>
                </React.Fragment>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}

// Default fragment-filter thresholds (used only when each filter is toggled
// on). Justified empirically on FOXRED1 in the conversation log: size-only
// drops ~85% of fragments and keeps ~65% of bp; quality-only drops the
// net-negative-evidence blocks. Both default OFF — user opts in.
const DEFAULT_MIN_FRAGMENT_SIZE = 20;
const DEFAULT_MIN_QUALITY = 0;

export default function ContextModal({ variant, contextWindow, onClose }) {
  // NB: do NOT name this `window` — it shadows the global `window` object
  // and breaks the Escape-key listener below (window.addEventListener fails
  // on a number).
  const windowBp = contextWindow || FALLBACK_WINDOW;
  const [nSpecies, setNSpecies] = useState(10);
  const [excludePrimates, setExcludePrimates] = useState(true);
  const [filterSize, setFilterSize] = useState(false);
  const [filterQuality, setFilterQuality] = useState(false);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Debounced fetch so dragging the slider / typing in the number input
  // doesn't hammer the backend.
  useEffect(() => {
    if (!variant) return;
    setLoading(true);
    setError(null);
    const timer = setTimeout(() => {
      api.getVariantContext(
        variant.chrom,
        variant.pos,
        windowBp,
        nSpecies,
        excludePrimates,
        filterSize,
        filterQuality,
        DEFAULT_MIN_FRAGMENT_SIZE,
        DEFAULT_MIN_QUALITY,
      )
        .then(d => {
          setData(d);
          setLoading(false);
        })
        .catch(err => {
          console.error('variant_context failed', err);
          setError(err.message);
          setLoading(false);
        });
    }, 200);
    return () => clearTimeout(timer);
  }, [variant, windowBp, nSpecies, excludePrimates, filterSize, filterQuality]);

  // Close on Escape for modal convention.
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  if (!variant) return null;

  const speciesCountHint = useMemo(() => {
    if (!data) return null;
    return `${data.n_blocks_in_window.toLocaleString()} blocks in window · `
         + `${data.n_species_available} species with coverage · `
         + `${data.n_species_selected} selected`;
  }, [data]);

  return (
    <div className="ctx-overlay" onClick={onClose}>
      <div className="ctx-modal" onClick={e => e.stopPropagation()}>
        <div className="ctx-modal-header">
          <div className="ctx-modal-title">
            <strong>evolutionary context prompt</strong>
            <span className="ctx-variant-meta">
              {variant.gene ? `${variant.gene} · ` : ''}
              <span className="mono-dim">{variant.chrom}:{variant.pos.toLocaleString()}</span>
              {' '}
              <span className="mono-dim">{variant.ref}&gt;{variant.alt}</span>
              {variant.label && (
                <span className={`label-pill ${variant.label}`}>{variant.label}</span>
              )}
            </span>
          </div>
          <div className="ctx-modal-controls">
            <label className="ctx-num">
              species
              <input
                type="number"
                min={1}
                max={50}
                value={nSpecies}
                onChange={e => {
                  const v = parseInt(e.target.value, 10);
                  if (!isNaN(v)) setNSpecies(Math.max(1, Math.min(50, v)));
                }}
              />
            </label>
            <label className="ctx-check">
              <input
                type="checkbox"
                checked={excludePrimates}
                onChange={e => setExcludePrimates(e.target.checked)}
              />
              exclude primates
            </label>
            <label className="ctx-check" title={`Drop fragments shorter than ${DEFAULT_MIN_FRAGMENT_SIZE} bp after gap-stripping`}>
              <input
                type="checkbox"
                checked={filterSize}
                onChange={e => setFilterSize(e.target.checked)}
              />
              size ≥ {DEFAULT_MIN_FRAGMENT_SIZE} bp
            </label>
            <label className="ctx-check" title="Drop fragments whose parent block has net-negative ROAST score per base per species pair">
              <input
                type="checkbox"
                checked={filterQuality}
                onChange={e => setFilterQuality(e.target.checked)}
              />
              quality ≥ {DEFAULT_MIN_QUALITY}
            </label>
            <button className="ctx-close" onClick={onClose}>×</button>
          </div>
        </div>

        <div className="ctx-modal-subheader">
          <div>{loading ? 'building context…' : speciesCountHint}</div>
          {data && data.filter && (() => {
            const f = data.filter;
            const anyOn = f.filter_size || f.filter_quality;
            const dropped = f.total_fragments_before - f.total_fragments_after;
            return (
              <div className={`ctx-filter-status ${anyOn ? 'on' : 'off'}`}>
                <span className={`filter-pill ${f.filter_size ? 'pill-on' : 'pill-off'}`}>
                  size ≥ {f.min_fragment_size} bp · {f.filter_size ? 'ON' : 'OFF'}
                </span>
                {' '}
                <span className={`filter-pill ${f.filter_quality ? 'pill-on' : 'pill-off'}`}>
                  quality ≥ {f.min_quality} · {f.filter_quality ? 'ON' : 'OFF'}
                </span>
                {anyOn ? (
                  <>
                    {' '}· <strong>{dropped.toLocaleString()}</strong> fragments dropped
                    {' '}({f.total_fragments_after.toLocaleString()} of {f.total_fragments_before.toLocaleString()} kept ·
                    {' '}{f.total_bp_after.toLocaleString()} of {f.total_bp_before.toLocaleString()} bp kept)
                  </>
                ) : (
                  <>
                    {' '}· showing every fragment in the window — toggle a filter above to clean it up.
                  </>
                )}
              </div>
            );
          })()}
          <div className="ctx-hint">
            Adaptive-stratified species selection runs over species with coverage in
            the 8,192bp window. Fragments are concatenated in human-coordinate order
            with gaps stripped. Block boundaries are shown as <code>|</code>.
            Click <code>+</code> to reveal a species' joined sequence.
          </div>
        </div>

        <div className="ctx-modal-body">
          {error && <div className="error">Error: {error}</div>}
          {data && (
            <>
              <div className="ctx-species-list">
                {data.species.map(s => (
                  <SpeciesContextRow key={s.assembly} species={s} />
                ))}
              </div>

              <div className="ctx-human-section">
                <div className="ctx-section-title">
                  human reference · {data.window.toLocaleString()}bp window ·
                  {' '}<span className="mono-dim">{data.chrom}:{data.window_start.toLocaleString()}–{data.window_end.toLocaleString()}</span>
                  {' '}· variant position highlighted
                </div>
                <div className="seq-view">
                  <SequenceRows
                    seq={data.human_seq}
                    start={data.window_start}
                    highlightOffset={data.variant_offset_in_window}
                    width={80}
                  />
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
