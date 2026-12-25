export type HtrCell = {
  cell_id: string
  table: number
  row: number
  col: number
  box: [number, number, number, number]
  polygon: [number, number][]
  flags: string[]
  reading: string | null
  normalized: string | null
  confidence: number | null
}

export type HtrRow = {
  record_id: string
  row_index: number
  row_number: number
  flags: string[]
  name: {
    cell_id: string
    raw: string
    surname: string | null
    given_names: string | null
    occupation: string | null
    confidence: number | null
    model: string
    box: [number, number, number, number]
    crop: string | null
  }
  birth: {
    cell_ids: string[]
    raw: string
    normalized: string | null
    norm_status: string | null
    confidence: number | null
    model: string
    skipped: string | null
    assistant_comparison: string | null
    box: [number, number, number, number]
    crop: string | null
  }
}

export type HtrGalleryItem = {
  id: string
  kind: 'name' | 'date'
  row_number: number
  crop: string
  text: string
  normalized?: string | null
  confidence: number | null
  flags: string[]
}

export type HtrFigure = {
  file: string
  title_en: string
  title_sv: string
  license: string
  credit: string
  src: string
}

export type HtrDemoData = {
  schema_version: string
  generated_at: string
  library_version: string
  library_commit: string
  document_id: string
  page_id: string
  credit: {
    rotemansarkivet: string
    dare: string
    disclaimer: string
    license: string
  }
  image: {
    src: string
    width: number
    height: number
    sha256: string
  }
  geometry: {
    table_box: [number, number, number, number]
    columns: { col: number; box: [number, number, number, number] }[]
    rows: { row: number; box: [number, number, number, number] }[]
  }
  cells: HtrCell[]
  rows: HtrRow[]
  gallery: HtrGalleryItem[]
  challenge: {
    record_id: string
    row_number: number
    crop: string | null
    box: [number, number, number, number]
    options: string[]
    swedish_lion: {
      text: string
      normalized: string | null
      confidence: number | null
      model: string
    }
    assistant: {
      text: string | null
    }
  }
  pipeline_samples: {
    cell_count: number
    row_count: number
    jsonl_preview: string[]
    page_xml_preview: string
    date_norm_example: {
      input: string
      normalized: string
      status: string
    }
    redaction: {
      before_src: string
      after_src: string
      redacted_cells: number
      sample_cell: {
        cell_id: string
        row_index: number
        col_index: number
        flags: string[]
        readings: { text: string; kind: string; source: string }[]
      }
    }
  }
  figures: HtrFigure[]
  evaluation: {
    finnish_cascade: { key: string; pct: number; n: number }[]
    swedish_dare: { key: string; pct: number; n: number }[]
  }
}
