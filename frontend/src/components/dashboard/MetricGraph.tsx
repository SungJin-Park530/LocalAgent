export interface GraphSeries { name: string; color: string; values: (number | null | undefined)[] }

export function MetricGraph({ series, max, compact = false }: { series: GraphSeries[]; max: number; compact?: boolean }) {
  const width = 600
  const height = 180
  const ceiling = Math.max(max, 1)
  return <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true" className={compact ? 'metric-sparkline' : 'metric-chart-svg'}>
    {series.flatMap((item, seriesIndex) => {
      const groups: string[][] = []
      let group: string[] = []
      item.values.slice(-60).forEach((value, index, values) => {
        if (value == null || !Number.isFinite(value)) {
          if (group.length) groups.push(group)
          group = []
          return
        }
        const x = width - (values.length - 1 - index) * width / 59
        const y = height - Math.max(0, Math.min(value / ceiling, 1)) * height
        group.push(`${x.toFixed(1)},${y.toFixed(1)}`)
      })
      if (group.length) groups.push(group)
      return groups.map((points, groupIndex) => <g key={`${seriesIndex}-${groupIndex}`}>
        {!compact && points.length > 1 && <polygon points={`${points[0].split(',')[0]},${height} ${points.join(' ')} ${points[points.length - 1].split(',')[0]},${height}`} fill={item.color} opacity="0.08" />}
        <polyline points={points.join(' ')} fill="none" stroke={item.color} strokeWidth={compact ? 5 : 2.5} vectorEffect={compact ? undefined : 'non-scaling-stroke'} strokeLinejoin="round" strokeLinecap="round" />
      </g>)
    })}
  </svg>
}