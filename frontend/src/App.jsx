import React, { useState, useEffect, useRef, useCallback } from 'react';
import * as api from './api.js';
import Controls from './Controls.jsx';
import ChromosomeBrowser from './ChromosomeBrowser.jsx';
import BlockDetail from './BlockDetail.jsx';
import VariantPanel from './VariantPanel.jsx';

const DEFAULT_CHROM = 'chr22';
const DEFAULT_VIEW_START = 10_500_000;
const DEFAULT_VIEW_END = 11_000_000;

export default function App() {
  const [chromosomes, setChromosomes] = useState([]);
  const [chromosome, setChromosome] = useState(DEFAULT_CHROM);
  const [viewStart, setViewStart] = useState(DEFAULT_VIEW_START);
  const [viewEnd, setViewEnd] = useState(DEFAULT_VIEW_END);

  const [coverageData, setCoverageData] = useState(null);
  const [blocksData, setBlocksData] = useState(null);
  const [blockDetail, setBlockDetail] = useState(null);

  // Whether to hide close primates from the view. The backend always returns
  // the full species set; this toggle filters them out client-side so we don't
  // refetch when flipping it. Default true to match the VEP-relevant view.
  const [excludePrimates, setExcludePrimates] = useState(true);

  // Right-hand variant panel — collapsed state is local UI, doesn't affect data.
  const [variantPanelCollapsed, setVariantPanelCollapsed] = useState(false);

  // The currently-pinned variant, if any. Set when the user clicks a row in
  // the VariantPanel; drawn as a red vertical marker in the main browser.
  // Cleared when the user navigates to a different chromosome or clicks ×.
  const [variantMarker, setVariantMarker] = useState(null);

  // Window size used both for jumping to a clicked variant in the main view
  // and for constructing the evolutionary context prompt in the modal.
  // Owned at App-level so changing the dropdown in Controls also changes
  // what the variant panel and context modal see.
  const [contextWindow, setContextWindow] = useState(8192);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Load chromosomes once on mount
  useEffect(() => {
    api.listChromosomes()
      .then(data => setChromosomes(data.chromosomes))
      .catch(err => setError(`Failed to load chromosomes: ${err.message}`));
  }, []);

  // Debounce coverage reload on view change
  const reloadTimer = useRef(null);
  useEffect(() => {
    if (reloadTimer.current) clearTimeout(reloadTimer.current);
    reloadTimer.current = setTimeout(() => {
      setLoading(true);
      setError(null);

      // Coverage is always fetched (works at all zoom levels)
      api.getCoverage(chromosome, Math.floor(viewStart), Math.floor(viewEnd), 500)
        .then(data => {
          setCoverageData(data);
          setLoading(false);
        })
        .catch(err => {
          setError(err.message);
          setLoading(false);
        });

      // Individual blocks only when zoomed in enough
      const rangeBp = viewEnd - viewStart;
      if (rangeBp <= 100_000) {
        api.getBlocks(chromosome, Math.floor(viewStart), Math.floor(viewEnd), 1000)
          .then(data => setBlocksData(data))
          .catch(err => console.warn('blocks fetch failed:', err.message));
      } else {
        setBlocksData(null);
      }
    }, 150);

    return () => {
      if (reloadTimer.current) clearTimeout(reloadTimer.current);
    };
  }, [chromosome, viewStart, viewEnd]);

  // Reset view when switching chromosomes
  const handleChromosomeChange = useCallback((newChrom) => {
    const info = chromosomes.find(c => c.chrom === newChrom);
    if (info) {
      // Start at the beginning of the aligned region, showing first 500kb
      const start = info.aligned_start;
      const end = Math.min(info.aligned_end, start + 500_000);
      setViewStart(start);
      setViewEnd(end);
    }
    setChromosome(newChrom);
    setBlockDetail(null);
    setVariantMarker(null);  // manual chrom change = clear any pinned variant
  }, [chromosomes]);

  // Clicking a block fetches its detail
  const handleBlockClick = useCallback(async (block) => {
    try {
      const detail = await api.getBlockDetail(chromosome, block.start, block.end);
      setBlockDetail(detail);
    } catch (err) {
      console.error(err);
    }
  }, [chromosome]);

  // Pan/zoom helpers used by the browser component
  const handleViewChange = useCallback((newStart, newEnd) => {
    if (newEnd - newStart < 100) {
      return;  // don't allow zooming beyond 100bp (no data at that scale)
    }
    if (newEnd - newStart > 20_000_000) {
      return;  // backend cap
    }
    setViewStart(Math.max(0, newStart));
    setViewEnd(Math.max(newStart + 1, newEnd));
  }, []);

  // Jump to a specific variant from the VariantPanel. Unlike handleViewChange,
  // this also switches chromosome if needed, pins the variant as a marker,
  // and clears any open block detail.
  const handleJumpToVariant = useCallback((chrom, newStart, newEnd, variant) => {
    setChromosome(chrom);
    setViewStart(Math.max(0, newStart));
    setViewEnd(Math.max(newStart + 1, newEnd));
    setBlockDetail(null);
    setVariantMarker(variant || null);
  }, []);

  return (
    <div className="app">
      <header>
        <h1>multiz100way browser</h1>
        <div className="subtitle">
          Interactive view of whole-genome alignment blocks.
          Scroll over the plot to zoom, click-drag to pan, click any block to inspect species sequences.
        </div>
      </header>

      <Controls
        chromosomes={chromosomes}
        chromosome={chromosome}
        onChromosomeChange={handleChromosomeChange}
        viewStart={viewStart}
        viewEnd={viewEnd}
        onViewChange={handleViewChange}
        loading={loading}
        excludePrimates={excludePrimates}
        onTogglePrimates={() => setExcludePrimates(p => !p)}
        contextWindow={contextWindow}
        onContextWindowChange={setContextWindow}
      />

      {error && <div className="error">Error: {error}</div>}

      <div className={`main-body ${variantPanelCollapsed ? 'panel-collapsed' : ''}`}>
        <div className="browser-col">
          <ChromosomeBrowser
            coverageData={coverageData}
            blocksData={blocksData}
            viewStart={viewStart}
            viewEnd={viewEnd}
            onViewChange={handleViewChange}
            onBlockClick={handleBlockClick}
            excludePrimates={excludePrimates}
            chromosomeInfo={chromosomes.find(c => c.chrom === chromosome) || null}
            variantMarker={variantMarker && variantMarker.chrom === chromosome ? variantMarker : null}
          />

          {blockDetail && (
            <BlockDetail
              detail={blockDetail}
              onClose={() => setBlockDetail(null)}
              excludePrimates={excludePrimates}
            />
          )}
        </div>

        <VariantPanel
          onJumpToVariant={handleJumpToVariant}
          collapsed={variantPanelCollapsed}
          onToggleCollapsed={() => setVariantPanelCollapsed(c => !c)}
          contextWindow={contextWindow}
        />
      </div>
    </div>
  );
}
