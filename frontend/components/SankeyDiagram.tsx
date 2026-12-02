'use client'

import { useEffect, useRef, useState } from 'react'
import * as d3 from 'd3'
import { sankey, sankeyLinkHorizontal, SankeyGraph, SankeyNode, SankeyLink } from 'd3-sankey'
import { formatCurrency } from '@/lib/utils'

interface Props {
  income: number
  expenses: { category: string; amount: number }[]
}

const FLOW_COLORS = ['#0088FE', '#00C49F', '#FFBB28', '#FF8042', '#8884D8', '#82ca9d', '#ffc658', '#ff7c7c']

export function SankeyDiagram({ income, expenses }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const [width, setWidth] = useState(0)

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const measure = () => setWidth(el.clientWidth)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const narrow = width > 0 && width < 640

  useEffect(() => {
    if (!svgRef.current || !income || expenses.length === 0 || width < 640) return

    d3.select(svgRef.current).selectAll('*').remove()

    const nodes: { name: string }[] = [
      { name: 'Income' },
      ...expenses.map(e => ({ name: e.category }))
    ]

    const links = expenses.map((expense, idx) => ({
      source: 0,
      target: idx + 1,
      value: expense.amount
    }))

    const data: SankeyGraph<SankeyNode<{}, {}>, SankeyLink<{}, {}>> = { nodes, links } as any

    const height = Math.max(360, 48 * expenses.length + 80)
    const margin = { top: 16, right: 180, bottom: 16, left: 16 }

    const sankeyGenerator = sankey<SankeyNode<{}, {}>, SankeyLink<{}, {}>>()
      .nodeWidth(18)
      .nodePadding(18)
      .extent([[margin.left, margin.top], [width - margin.right, height - margin.bottom]])

    const { nodes: sankeyNodes, links: sankeyLinks } = sankeyGenerator(data)

    const svg = d3.select(svgRef.current)
      .attr('viewBox', `0 0 ${width} ${height}`)
      .attr('preserveAspectRatio', 'xMidYMid meet')
      .style('width', '100%')
      .style('height', 'auto')

    svg.append('g')
      .selectAll('path')
      .data(sankeyLinks)
      .join('path')
      .attr('d', sankeyLinkHorizontal())
      .attr('stroke', (d: any) => FLOW_COLORS[d.target.index % FLOW_COLORS.length])
      .attr('stroke-width', (d: any) => Math.max(1, d.width))
      .attr('fill', 'none')
      .attr('opacity', 0.5)

    svg.append('g')
      .selectAll('rect')
      .data(sankeyNodes)
      .join('rect')
      .attr('x', (d: any) => d.x0)
      .attr('y', (d: any) => d.y0)
      .attr('height', (d: any) => Math.max(1, d.y1 - d.y0))
      .attr('width', (d: any) => d.x1 - d.x0)
      .attr('fill', (d: any, i: number) => i === 0 ? '#10B981' : FLOW_COLORS[(i - 1) % FLOW_COLORS.length])
      .attr('opacity', 0.8)

    svg.append('g')
      .selectAll('text')
      .data(sankeyNodes)
      .join('text')
      .attr('x', (d: any) => d.x0 < width / 2 ? d.x1 + 6 : d.x0 - 6)
      .attr('y', (d: any) => (d.y1 + d.y0) / 2)
      .attr('dy', '0.35em')
      .attr('text-anchor', (d: any) => d.x0 < width / 2 ? 'start' : 'end')
      .style('font-size', '12px')
      .style('font-weight', '500')
      .text((d: any) => `${d.name} (${formatCurrency(d.value)})`)

  }, [income, expenses, width])

  if (!income || expenses.length === 0) {
    return (
      <div className="text-center py-12 text-gray-500">
        No data available for the selected period
      </div>
    )
  }

  const largest = Math.max(income, ...expenses.map((expense) => expense.amount), 1)

  return (
    <div ref={containerRef} className="w-full">
      {narrow ? (
        <div className="space-y-3">
          <div>
            <div className="mb-1 flex items-baseline justify-between gap-3">
              <span className="font-medium text-gray-900">Income</span>
              <span className="font-semibold text-gray-900">{formatCurrency(income)}</span>
            </div>
            <div className="h-3 overflow-hidden rounded-full bg-gray-100">
              <div className="h-full rounded-full bg-emerald-500" style={{ width: '100%' }} />
            </div>
          </div>
          {expenses.map((expense, index) => (
            <div key={expense.category}>
              <div className="mb-1 flex items-baseline justify-between gap-3">
                <span className="min-w-0 text-gray-800">{expense.category}</span>
                <span className="shrink-0 font-semibold text-gray-900">{formatCurrency(expense.amount)}</span>
              </div>
              <div className="h-2.5 overflow-hidden rounded-full bg-gray-100">
                <div
                  className="h-full rounded-full"
                  style={{
                    width: `${Math.max(4, (expense.amount / largest) * 100)}%`,
                    backgroundColor: FLOW_COLORS[index % FLOW_COLORS.length],
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <svg ref={svgRef} role="img" aria-label="Money flow" />
      )}
    </div>
  )
}
