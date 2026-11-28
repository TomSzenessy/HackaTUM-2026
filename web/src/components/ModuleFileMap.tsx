import { useId, useMemo, useState } from 'react'
import type { GraphEdge, GraphFile, GraphModule } from '../types'
import { basename, cn, dirname, formatNumber } from '../lib/format'
import { useElementSize } from '../lib/hooks'
import { edgeTone } from './ArchitectureMap'

interface ModuleFileMapProps {
  module: GraphModule
  files: GraphFile[]
  edges: GraphEdge[]
  selectedFileId?: string | null
  focusNodeIds?: string[]
  focusEdgeIds?: string[]
  onSelectFile: (fileId: string) => void
  height?: number
}

interface Box {
  file: GraphFile
  x: number
  y: number
  width: number
  height: number
  column: number
}

export function ModuleFileMap({
  module,
  files,
  edges,
  selectedFileId,
  focusNodeIds,
  focusEdgeIds,
  onSelectFile,
  height = 520,
}: ModuleFileMapProps) {
  const [stageRef, size] = useElementSize<HTMLDivElement>()
  const arrowId = useId()
  const [hoveredFile, setHoveredFile] = useState<string | null>(null)
  const [hoveredEdge, setHoveredEdge] = useState<GraphEdge | null>(null)

  const moduleFiles = useMemo(
    () =>
      files
        .filter((file) => file.module_id === module.id)
        .slice()
        .sort((a, b) => b.hotspot_score - a.hotspot_score),
    [files, module.id]
  )
  const columns = size.width < 420 ? 1 : 2
  const rows = Math.ceil(moduleFiles.length / columns)
  const contentHeight = Math.max(height, 118 + rows * 112 + Math.max(0, rows - 1) * 16)

  const layout = useMemo(() => {
    if (!size.width) return [] as Box[]
    const padX = 24
    const top = 94
    const bottom = 24
    const gapX = 18
    const cardWidth = (size.width - padX * 2 - gapX * (columns - 1)) / columns
    const cardHeight = Math.max(
      112,
      Math.min(
        194,
        (contentHeight - top - bottom - (rows - 1) * 16) / Math.max(rows, 1)
      )
    )
    const totalHeight = rows * cardHeight + (rows - 1) * 16
    const startY = top + Math.max(0, (contentHeight - top - bottom - totalHeight) / 2)
    return moduleFiles.map((file, index) => {
      const column = index % columns
      const row = Math.floor(index / columns)
      return {
        file,
        x: padX + column * (cardWidth + gapX),
        y: startY + row * (cardHeight + 16),
        width: cardWidth,
        height: cardHeight,
        column,
      }
    })
  }, [moduleFiles, size.width, columns, rows, contentHeight])

  const boxById = useMemo(() => new Map(layout.map((box) => [box.file.id, box])), [layout])

  const fileEdges = useMemo(() => {
    return edges
      .filter((edge) => {
        const source = boxById.get(edge.source_id)
        const target = boxById.get(edge.target_id)
        return Boolean(source && target)
      })
      .map((edge) => {
        const source = boxById.get(edge.source_id)!
        const target = boxById.get(edge.target_id)!
        const forward = target.x > source.x
        const sameColumn = source.column === target.column
        let sx = forward ? source.x + source.width : source.x
        let tx = forward ? target.x : target.x + target.width
        const sy = source.y + source.height / 2
        const ty = target.y + target.height / 2
        let c1x = sx + (forward ? 50 : -50)
        let c2x = tx + (forward ? -50 : 50)
        let c1y = sy
        let c2y = ty
        if (sameColumn) {
          sx = source.x + source.width
          tx = target.x + target.width
          c1x = sx + 44
          c2x = tx + 44
          c1y = sy
          c2y = ty
        }
        return {
          edge,
          path: `M ${sx} ${sy} C ${c1x} ${c1y}, ${c2x} ${c2y}, ${tx} ${ty}`,
          tone: edgeTone(edge),
        }
      })
  }, [edges, boxById])

  const activeFile = hoveredFile
  const selected = selectedFileId
  const hasFocusedEdges = fileEdges.some(({ edge }) => focusEdgeIds?.includes(edge.id))
  const flaggedFiles = new Set(fileEdges.flatMap(({ edge, tone }) =>
    tone === 'layer' || tone === 'cycle' ? [edge.source_id, edge.target_id] : []
  ))

  return (
    <div className="file-map" id="file-map" tabIndex={0} aria-label="Scrollable file graph">
      <div className="file-map__stage" ref={stageRef} style={{ height: contentHeight }}>
        <div className="file-map__grid" aria-hidden />
        <span className="file-map__method">
          Ranked by hotspot pressure <span className="dot-sep">·</span> H = composite score
        </span>
        <div className="file-map__title">
          <span className="eyebrow">Inside module</span>
          <div>
            <span className="file-map__name">{module.name}</span>
            <span className="file-map__badge">{module.layer}</span>
          </div>
          <span className="file-map__caption">
            {moduleFiles.length} key files
            <span className="dot-sep">·</span>
            {formatNumber(module.loc)} LOC
            <span className="dot-sep">·</span>
            health {module.health_score}
          </span>
        </div>
        {!moduleFiles.length && <p className="file-map__empty">No files are included for this module.</p>}

        <svg
          className="file-map__edges"
          width={size.width}
          height={size.height}
          viewBox={`0 0 ${Math.max(1, size.width)} ${Math.max(1, size.height)}`}
          aria-hidden
        >
          <defs>
            <marker
              id={`${arrowId}-neutral`}
              viewBox="0 0 8 8"
              refX="7"
              refY="4"
              markerWidth="5"
              markerHeight="5"
              orient="auto-start-reverse"
            >
              <path d="M0 0 8 4 0 8z" fill="var(--muted)" />
            </marker>
            <marker
              id={`${arrowId}-accent`}
              viewBox="0 0 8 8"
              refX="7"
              refY="4"
              markerWidth="5.5"
              markerHeight="5.5"
              orient="auto-start-reverse"
            >
              <path d="M0 0 8 4 0 8z" fill="var(--accent-deep)" />
            </marker>
          </defs>
          {fileEdges.map(({ edge, path, tone }) => (
            <g
              key={edge.id}
              className={cn(
                'file-edge',
                `file-edge--${tone}`,
                (hasFocusedEdges ? !focusEdgeIds?.includes(edge.id) :
                  activeFile && edge.source_id !== activeFile && edge.target_id !== activeFile) && 'is-dimmed',
                focusEdgeIds?.includes(edge.id) && 'is-focused',
                hoveredEdge?.id === edge.id && 'is-hovered'
              )}
            >
              <path
                d={path}
                className="file-edge__line"
                markerEnd={tone === 'cochange' ? undefined :
                  `url(#${arrowId}-${tone === 'cycle' || tone === 'layer' ? 'accent' : 'neutral'})`}
              />
              <path
                d={path}
                className="file-edge__hit"
                onPointerEnter={() => setHoveredEdge(edge)}
                onPointerLeave={() => setHoveredEdge(null)}
              />
            </g>
          ))}
        </svg>

        {layout.map((box) => {
          const { file } = box
          const active = activeFile === file.id || selected === file.id
          const dimmed =
            activeFile !== null &&
            activeFile !== file.id &&
            !(hoveredEdge?.source_id === file.id || hoveredEdge?.target_id === file.id)
          return (
            <button
              type="button"
              key={file.id}
              data-layer={module.layer}
              aria-current={selected === file.id ? 'location' : undefined}
              className={cn(
                'file-card',
                selected === file.id && 'is-selected',
                active && 'is-active',
                dimmed && 'is-dimmed',
                focusNodeIds?.includes(file.id) && 'is-focused',
              )}
              style={{
                left: box.x,
                top: box.y,
                width: box.width,
                height: box.height,
              }}
              onPointerEnter={() => setHoveredFile(file.id)}
              onPointerLeave={() => setHoveredFile(null)}
              onFocus={() => setHoveredFile(file.id)}
              onBlur={() => setHoveredFile(null)}
              onClick={() => onSelectFile(file.id)}
            >
              <span className="file-card__top">
                <span className="file-card__name" title={file.path}>
                  {basename(file.path)}
                </span>
                <span className="file-card__hotspot">
                  {flaggedFiles.has(file.id) && <span className="file-card__warning" title="In a dependency cycle or rule violation" aria-label="Flagged dependency">⚠ </span>}
                  <small>H</small>
                  {file.hotspot_score}
                </span>
              </span>
              <span className="file-card__path">{dirname(file.path)}</span>
              <span className="file-card__metrics">
                <span>
                  <small>LOC</small>
                  <strong>{formatNumber(file.loc)}</strong>
                </span>
                <span>
                  <small>FAN IN</small>
                  <strong>{file.fan_in}</strong>
                </span>
                <span>
                  <small>FAN OUT</small>
                  <strong>{file.fan_out}</strong>
                </span>
                <span>
                  <small>CHURN</small>
                  <strong>{file.churn}</strong>
                </span>
              </span>
              <span className="file-card__bottom">
                <span
                  className={cn('file-card__test', file.has_test_file && 'has-test')}
                  title={file.has_test_file ? 'Test file exists' : 'No test file'}
                >
                  <span className="file-card__test-dot" />
                  {file.has_test_file ? 'tested' : 'no test'}
                </span>
                <span className="file-card__lcom">LCOM {file.lcom.toFixed(2)}</span>
              </span>
              <span className="file-card__meter" aria-hidden>
                <span style={{ width: `${file.hotspot_score}%` }} />
              </span>
            </button>
          )
        })}
        <span className="file-map__coord" aria-hidden>
          {module.id.toUpperCase()} / FILE LENS
        </span>
      </div>
    </div>
  )
}
