import React from 'react';

// Panel that shows the full gapped sequences for one specific alignment block.
// Opens when the user clicks a block in the main view. Shows each species as
// a row with its assembly name, common name, divergence time, the source
// coordinates (species chrom/start/end/strand), and the gapped DNA.

function formatLocus(r) {
  // The species-coord columns only exist in parquets built after we started
  // capturing them. Fall back gracefully when they're missing.
  if (r.species_chrom == null || r.species_start == null || r.species_end == null) {
    return '—';
  }
  const s = r.species_start.toLocaleString();
  const e = r.species_end.toLocaleString();
  const strand = r.strand ? ` (${r.strand})` : '';
  return `${r.species_chrom}:${s}–${e}${strand}`;
}

export default function BlockDetail({ detail, onClose, excludePrimates }) {
  if (!detail) return null;

  // Filter primates here too so the global toggle flows through. The backend
  // tags every row with `is_primate`, so we don't have to maintain a separate
  // primate list on the frontend.
  const rows = excludePrimates
    ? detail.rows.filter(r => !r.is_primate)
    : detail.rows;

  return (
    <div className="block-detail">
      <div className="block-detail-header">
        <div>
          <strong>{detail.chrom}:{detail.start.toLocaleString()}–{detail.end.toLocaleString()}</strong>
          <span style={{ marginLeft: 12, color: '#888' }}>
            span = {detail.span} bp · {rows.length} species shown
            {excludePrimates && rows.length !== detail.n_species &&
              ` (${detail.n_species - rows.length} primates hidden)`}
            {detail.score != null && ` · score = ${Math.round(detail.score).toLocaleString()}`}
          </span>
        </div>
        <button onClick={onClose}>×</button>
      </div>
      <div className="block-detail-body">
        <table>
          <thead>
            <tr>
              <th>assembly</th>
              <th>common name</th>
              <th style={{ textAlign: 'right' }}>Mya</th>
              <th>source locus</th>
              <th style={{ textAlign: 'right' }}>len</th>
              <th style={{ textAlign: 'right' }}>gaps</th>
              <th>sequence (column-aligned, gaps preserved)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.assembly}>
                <td>{r.assembly}</td>
                <td>{r.name}</td>
                <td style={{ textAlign: 'right' }}>{r.mya}</td>
                <td style={{ fontFamily: 'monospace', fontSize: 11 }}>{formatLocus(r)}</td>
                <td style={{ textAlign: 'right' }}>{r.length}</td>
                <td style={{ textAlign: 'right' }}>
                  {r.gap_count} ({Math.round(100 * r.gap_count / r.length)}%)
                </td>
                <td className="seq-cell">{r.gapped_seq}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="block-detail-footer">
        Human span = {detail.span} bp.
        Species lines have {rows[0]?.length || 0} gapped columns
        ({(rows[0]?.length || 0) - detail.span} gap columns).
        Source-locus column is the aligned region in each species' own assembly
        (forward-strand 0-based half-open; original MAF strand in parens).
        Click outside or press × to close.
      </div>
    </div>
  );
}
