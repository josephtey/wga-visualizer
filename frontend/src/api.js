// Small fetch wrappers for the backend API.
// Set VITE_API_BASE at build time to point at a non-local backend.
const BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000/api';

async function get(path, params = {}) {
  const qs = new URLSearchParams(params).toString();
  const url = `${BASE}${path}${qs ? '?' + qs : ''}`;
  const r = await fetch(url);
  if (!r.ok) {
    const detail = await r.text().catch(() => '');
    throw new Error(`${r.status} ${r.statusText}${detail ? ': ' + detail : ''}`);
  }
  return r.json();
}

export const listChromosomes = () =>
  get('/chromosomes');

export const getCoverage = (chrom, start, end, nBins = 500) =>
  get('/coverage', { chrom, start, end, n_bins: nBins });

export const getBlocks = (chrom, start, end, limit = 500) =>
  get('/blocks', { chrom, start, end, limit });

export const getBlockDetail = (chrom, start, end) =>
  get('/block_detail', { chrom, start, end });

export const listVariantDatasets = () =>
  get('/variant_datasets');

export const listVariants = (dataset, limit = 200, offset = 0, label = '', coding = '', search = '') =>
  get('/variants', { dataset, limit, offset, label, coding, search });

export const getVariantSequence = (chrom, pos, window = 8192, ref = '') =>
  get('/variant_sequence', { chrom, pos, window, ref });

export const getVariantContext = (
  chrom,
  pos,
  window = 8192,
  nSpecies = 10,
  excludePrimates = true,
  filterSize = false,
  filterQuality = false,
  minFragmentSize = 20,
  minQuality = 0,
) =>
  get('/variant_context', {
    chrom,
    pos,
    window,
    n_species: nSpecies,
    exclude_primates: excludePrimates,
    filter_size: filterSize,
    filter_quality: filterQuality,
    min_fragment_size: minFragmentSize,
    min_quality: minQuality,
  });
