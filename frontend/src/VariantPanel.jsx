import React, { useEffect, useState, useCallback } from 'react';
import * as api from './api.js';
import ContextModal from './ContextModal.jsx';

// Right-side collapsible pane with tabs for COSMIC / ClinVar easy missense.
// Clicking a variant jumps the main view to a window centered on the variant
// (size controlled by the `contextWindow` dropdown in the Controls bar) and
// pins it as a marker. The "generate evolutionary context prompt" button
// opens a modal that constructs and visualizes the WGA-ICL context prompt
// for the selected variant, using the same window size.

function VariantRow({ v, onClick, selected }) {
  const dotClass = v.label === 'pathogenic' ? 'dot-path' : 'dot-benign';
  // Abbreviate the genomic element for the compact badge; full element name
  // shown in the hover tooltip so users can tell e.g. 5'UTR from 3'UTR.
  const elemAbbrev = {
    CDS: 'CDS',
    intron: 'intron',
    '5UTR': "5'UTR",
    '3UTR': "3'UTR",
    intergenic: 'interg.',
    ncRNA: 'ncRNA',
    splice_site: 'splice',
  }[v.genomic_element] || (v.genomic_element || '?');
  const codingClass = v.coding_class === 'coding' ? 'elem-coding' : 'elem-noncoding';
  return (
    <li
      className={`variant-row ${selected ? 'selected' : ''}`}
      onClick={() => onClick(v)}
      title={`${v.chrom}:${v.pos.toLocaleString()} ${v.ref}>${v.alt}`
        + `${v.gene ? ` · ${v.gene}` : ''}`
        + ` · ${v.label}`
        + `${v.genomic_element ? ` · ${v.genomic_element}` : ''}`
        + `${v.consequence ? ` · ${v.consequence}` : ''}`}
    >
      <span className={`dot ${dotClass}`} />
      <span className="v-gene">{v.gene || v.chrom}</span>
      <span className="v-loc">{v.chrom}:{v.pos.toLocaleString()}</span>
      <span className="v-change">{v.ref}&gt;{v.alt}</span>
      {v.genomic_element && (
        <span className={`elem-badge ${codingClass}`}>{elemAbbrev}</span>
      )}
    </li>
  );
}

export default function VariantPanel({ onJumpToVariant, collapsed, onToggleCollapsed, contextWindow }) {
  const [datasets, setDatasets] = useState([]);
  const [activeDataset, setActiveDataset] = useState(null);
  const [variants, setVariants] = useState([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState('');
  const [labelFilter, setLabelFilter] = useState('');  // '' | 'pathogenic' | 'benign'
  const [codingFilter, setCodingFilter] = useState('');  // '' | 'coding' | 'non-coding'
  const [loading, setLoading] = useState(false);
  const [selectedVariant, setSelectedVariant] = useState(null);
  const [showContextModal, setShowContextModal] = useState(false);

  const PAGE = 200;

  // Load dataset list on mount
  useEffect(() => {
    api.listVariantDatasets()
      .then(d => {
        setDatasets(d.datasets);
        if (d.datasets.length > 0 && !activeDataset) {
          setActiveDataset(d.datasets[0].name);
        }
      })
      .catch(err => console.error('variant_datasets failed', err));
  }, []);

  // Reload variants when active dataset / filters change
  useEffect(() => {
    if (!activeDataset) return;
    setLoading(true);
    const timer = setTimeout(() => {
      api.listVariants(activeDataset, PAGE, offset, labelFilter, codingFilter, search)
        .then(d => {
          setVariants(d.variants);
          setTotal(d.total);
          setLoading(false);
        })
        .catch(err => {
          console.error('variants failed', err);
          setLoading(false);
        });
    }, 120);
    return () => clearTimeout(timer);
  }, [activeDataset, offset, labelFilter, codingFilter, search]);

  // Reset pagination when the user changes filters/dataset
  useEffect(() => { setOffset(0); }, [activeDataset, labelFilter, codingFilter, search]);

  const handleVariantClick = useCallback((v) => {
    setSelectedVariant(v);
    const half = Math.floor(contextWindow / 2);
    const newStart = Math.max(0, v.pos - half);
    const newEnd = newStart + contextWindow;
    onJumpToVariant(v.chrom, newStart, newEnd, v);
  }, [onJumpToVariant, contextWindow]);

  if (collapsed) {
    return (
      <div className="variant-panel collapsed">
        <button className="collapse-btn" onClick={onToggleCollapsed} title="Show variants">
          ‹ variants
        </button>
      </div>
    );
  }

  const activeMeta = datasets.find(d => d.name === activeDataset);

  return (
    <div className="variant-panel">
      <div className="variant-panel-header">
        <span className="title">variants</span>
        <button className="collapse-btn" onClick={onToggleCollapsed} title="Collapse panel">
          ›
        </button>
      </div>

      <div className="dataset-tabs">
        {datasets.map(d => (
          <button
            key={d.name}
            className={`tab ${d.name === activeDataset ? 'active' : ''}`}
            onClick={() => setActiveDataset(d.name)}
            title={d.display}
          >
            {d.name === 'cosmic' ? 'COSMIC' : 'ClinVar easy'}
            <span className="tab-count">{d.total.toLocaleString()}</span>
          </button>
        ))}
      </div>

      {activeMeta && (
        <div className="dataset-meta">
          {activeMeta.display}
          <br />
          <span className="dot dot-path" /> {activeMeta.n_pathogenic.toLocaleString()} pathogenic ·
          {' '}<span className="dot dot-benign" /> {activeMeta.n_benign.toLocaleString()} benign
        </div>
      )}

      <div className="variant-filters">
        <input
          type="text"
          placeholder={activeMeta?.has_gene ? 'search gene or chrom:pos' : 'search chrom:pos'}
          value={search}
          onChange={e => setSearch(e.target.value)}
        />
        <div className="label-filter">
          <button
            className={labelFilter === '' ? 'active' : ''}
            onClick={() => setLabelFilter('')}
          >all</button>
          <button
            className={labelFilter === 'pathogenic' ? 'active' : ''}
            onClick={() => setLabelFilter('pathogenic')}
          >pathogenic</button>
          <button
            className={labelFilter === 'benign' ? 'active' : ''}
            onClick={() => setLabelFilter('benign')}
          >benign</button>
        </div>
        <div className="label-filter">
          <button
            className={codingFilter === '' ? 'active' : ''}
            onClick={() => setCodingFilter('')}
          >any region</button>
          <button
            className={codingFilter === 'coding' ? 'active' : ''}
            onClick={() => setCodingFilter('coding')}
          >coding</button>
          <button
            className={codingFilter === 'non-coding' ? 'active' : ''}
            onClick={() => setCodingFilter('non-coding')}
          >non-coding</button>
        </div>
      </div>

      <div className="variant-list-meta">
        {loading ? 'loading…' : `${total.toLocaleString()} matching · showing ${offset + 1}–${Math.min(offset + PAGE, total)}`}
      </div>

      <ul className="variant-list">
        {variants.map((v, i) => (
          <VariantRow
            key={`${v.chrom}-${v.pos}-${v.ref}-${v.alt}-${i}`}
            v={v}
            onClick={handleVariantClick}
            selected={selectedVariant &&
              selectedVariant.chrom === v.chrom &&
              selectedVariant.pos === v.pos &&
              selectedVariant.ref === v.ref &&
              selectedVariant.alt === v.alt}
          />
        ))}
        {variants.length === 0 && !loading && (
          <li className="empty">no variants match</li>
        )}
      </ul>

      <div className="pagination">
        <button
          disabled={offset === 0}
          onClick={() => setOffset(Math.max(0, offset - PAGE))}
        >‹ prev</button>
        <span className="page-info">{Math.floor(offset / PAGE) + 1} / {Math.max(1, Math.ceil(total / PAGE))}</span>
        <button
          disabled={offset + PAGE >= total}
          onClick={() => setOffset(offset + PAGE)}
        >next ›</button>
      </div>

      {selectedVariant && (
        <div className="selected-variant">
          <div className="selected-header">
            <strong>{selectedVariant.gene || selectedVariant.chrom}</strong>
            {' '}
            <span className="mono">{selectedVariant.chrom}:{selectedVariant.pos.toLocaleString()}</span>
            {' '}
            <span className="mono">{selectedVariant.ref}&gt;{selectedVariant.alt}</span>
            <span className={`label-pill ${selectedVariant.label}`}>{selectedVariant.label}</span>
          </div>
          {selectedVariant.consequence && (
            <div className="selected-sub">{selectedVariant.consequence}</div>
          )}
          <button
            className="ctx-prompt-btn"
            onClick={() => setShowContextModal(true)}
            title="Build the WGA-ICL evolutionary context prompt for this variant"
          >
            generate evolutionary context prompt
          </button>
        </div>
      )}

      {showContextModal && selectedVariant && (
        <ContextModal
          variant={selectedVariant}
          contextWindow={contextWindow}
          onClose={() => setShowContextModal(false)}
        />
      )}
    </div>
  );
}
