import React, { useState, useEffect } from 'react';

function formatBp(n) {
  return n.toLocaleString();
}

function formatRange(bp) {
  if (bp >= 1e6) return `${(bp / 1e6).toFixed(2)} Mb`;
  if (bp >= 1e3) return `${(bp / 1e3).toFixed(1)} kb`;
  return `${bp} bp`;
}

export default function Controls({
  chromosomes,
  chromosome,
  onChromosomeChange,
  viewStart,
  viewEnd,
  onViewChange,
  loading,
  excludePrimates,
  onTogglePrimates,
  contextWindow,
  onContextWindowChange,
}) {
  const [posInput, setPosInput] = useState('');
  const [rangeInput, setRangeInput] = useState('');

  // Keep the text inputs in sync when the view changes from panning/zooming
  useEffect(() => {
    setPosInput(String(Math.floor((viewStart + viewEnd) / 2)));
    setRangeInput(String(viewEnd - viewStart));
  }, [viewStart, viewEnd]);

  const jumpToPosition = () => {
    const pos = parseInt(posInput.replace(/[,_]/g, ''));
    const range = parseInt(rangeInput.replace(/[,_]/g, '')) || (viewEnd - viewStart);
    if (isNaN(pos)) return;
    onViewChange(pos - range / 2, pos + range / 2);
  };

  const zoom = (factor) => {
    const mid = (viewStart + viewEnd) / 2;
    const range = (viewEnd - viewStart) * factor;
    onViewChange(mid - range / 2, mid + range / 2);
  };

  const pan = (frac) => {
    const range = viewEnd - viewStart;
    const delta = range * frac;
    onViewChange(viewStart + delta, viewEnd + delta);
  };

  return (
    <div className="controls">
      <div className="control-row">
        <label>
          chromosome:
          <select value={chromosome} onChange={e => onChromosomeChange(e.target.value)}>
            {chromosomes.map(c => (
              <option key={c.chrom} value={c.chrom}>
                {c.chrom} ({formatRange(c.aligned_end - c.aligned_start)})
              </option>
            ))}
          </select>
        </label>

        <label>
          position:
          <input
            type="text"
            value={posInput}
            onChange={e => setPosInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && jumpToPosition()}
            placeholder="69511"
            style={{ width: 120 }}
          />
        </label>

        <label>
          range (bp):
          <input
            type="text"
            value={rangeInput}
            onChange={e => setRangeInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && jumpToPosition()}
            style={{ width: 90 }}
          />
        </label>

        <button onClick={jumpToPosition}>Go</button>

        <div style={{ flex: 1 }} />

        <div className="zoom-controls">
          <button onClick={() => pan(-0.5)} title="pan left">⟵</button>
          <button onClick={() => zoom(0.5)} title="zoom in">+</button>
          <button onClick={() => zoom(2)} title="zoom out">−</button>
          <button onClick={() => pan(0.5)} title="pan right">⟶</button>
        </div>

        <button
          className={`primate-toggle ${excludePrimates ? 'off' : 'on'}`}
          onClick={onTogglePrimates}
          title="Toggle whether close primates (chimp, gorilla, etc.) are shown across the app"
        >
          {excludePrimates ? 'primates: hidden' : 'primates: shown'}
        </button>

        <label title="Window used both for jumping to a clicked variant and for the evolutionary context prompt">
          context window:
          <select
            value={contextWindow}
            onChange={e => onContextWindowChange(parseInt(e.target.value, 10))}
          >
            <option value={8192}>8,192 bp</option>
            <option value={4096}>4,096 bp</option>
            <option value={2048}>2,048 bp</option>
            <option value={1024}>1,024 bp</option>
            <option value={512}>512 bp</option>
            <option value={256}>256 bp</option>
          </select>
        </label>

        {loading && <span className="loading">loading…</span>}
      </div>

      <div className="current-view">
        Viewing <span className="chrom">{chromosome}</span>:
        <span className="range">{formatBp(Math.floor(viewStart))} – {formatBp(Math.floor(viewEnd))}</span>
        <span className="width">({formatRange(viewEnd - viewStart)})</span>
      </div>
    </div>
  );
}
