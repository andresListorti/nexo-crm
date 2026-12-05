import { useEffect, useRef, useState } from 'react'
import { DndContext, DragOverlay, PointerSensor, useDroppable, useSensor, useSensors } from '@dnd-kit/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useApi } from '../api/client'
import { errorMessage, useCan, usePack } from '../api/hooks'
import type { Deal, PipelineGroup, Stage } from '../api/types'
import DealCard, { DealOverlay } from './DealCard'
import { withViewTransition } from '../lib/viewTransition'
import './pipeline.css'

const pipelineKey = ['pipeline']

function placeDeal(groups: PipelineGroup[], deal: Deal): PipelineGroup[] {
  return groups.map(group => {
    const deals = group.deals.filter(item => item.id !== deal.id)
    if (group.stage.key === deal.stage_key) deals.push(deal)
    return { ...group, deals, total_cents: deals.reduce((sum, item) => sum + item.amount_cents, 0) }
  })
}

function Column({ group, maxTotal, stages, canMove, pending, onMove }: {
  group: PipelineGroup; maxTotal: number; stages: Stage[]; canMove: boolean; pending: boolean
  onMove: (id: string, stageKey: string) => void
}) {
  const { t, i18n } = useTranslation()
  const lang = i18n.resolvedLanguage?.startsWith('es') ? 'es' : 'en'
  const { setNodeRef, isOver } = useDroppable({ id: group.stage.key, disabled: !canMove || pending })
  const currencies = [...new Set(group.deals.map(deal => deal.currency))]
  // The API has no aggregate currency. Keep different currencies separate.
  const totals = currencies.map(currency => new Intl.NumberFormat(lang, { style: 'currency', currency }).format(
    (currencies.length === 1 ? group.total_cents : group.deals.filter(deal => deal.currency === currency).reduce((sum, deal) => sum + deal.amount_cents, 0)) / 100))
  const level = maxTotal > 0 ? Math.max(0, Math.min(100, group.total_cents / maxTotal * 100)) : 0
  return <section ref={setNodeRef} aria-label={group.stage.label[lang]} className={`pipeline-column${isOver ? ' pipeline-column-over' : ''}`}>
    <svg className="pipeline-tide" viewBox="0 0 6 100" preserveAspectRatio="none" aria-hidden="true" focusable="false"><rect className="pipeline-tide-fill" x="0" y={100 - level} width="6" height={level} /></svg>
    <div className="pipeline-column-heading"><h2>{group.stage.label[lang]}</h2><p>{t('pipeline.dealCount', { count: group.deals.length })}</p><div className="pipeline-totals">{totals.length ? totals.map((total, index) => <p key={currencies[index]}>{total}</p>) : <p>{new Intl.NumberFormat(lang).format(group.total_cents / 100)}</p>}</div></div>
    <div className="pipeline-column-body">
      {group.deals.length === 0 && <p className="pipeline-empty">{t('pipeline.empty')}</p>}
      {group.deals.map(deal => <DealCard key={deal.id} deal={deal} stages={stages} canMove={canMove} pending={pending} onMove={onMove} />)}
    </div>
  </section>
}

export default function Board() {
  const api = useApi()
  const { t } = useTranslation()
  const pack = usePack()
  const canMove = useCan('deals:write')
  const client = useQueryClient()
  const moving = useRef(false)
  const [activeDeal, setActiveDeal] = useState<Deal | null>(null)
  const boardRef = useRef<HTMLDivElement>(null)
  function updateEdges() {
    const board = boardRef.current
    if (!board) return
    board.dataset.edgeLeft = String(board.scrollLeft > 1)
    board.dataset.edgeRight = String(board.scrollLeft + board.clientWidth < board.scrollWidth - 1)
  }
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 8 } }))
  const pipeline = useQuery({ queryKey: pipelineKey, queryFn: () => api<PipelineGroup[]>('/api/v1/pipeline'), retry: false })
  const mutation = useMutation({
    mutationFn: ({ id, stageKey }: { id: string; stageKey: string }) => api<Deal>(`/api/v1/deals/${id}/move`, { method: 'POST', body: { stage_key: stageKey } }),
    onMutate: async ({ id, stageKey }) => {
      await client.cancelQueries({ queryKey: pipelineKey })
      const previous = client.getQueryData<PipelineGroup[]>(pipelineKey)
      const deal = previous?.flatMap(group => group.deals).find(item => item.id === id)
      const stage = pack.data?.pipeline.find(item => item.key === stageKey)
      if (previous && deal && stage) withViewTransition(() => { client.setQueryData(pipelineKey, placeDeal(previous, { ...deal, stage_key: stageKey, outcome: stage.is_won ? 'won' : stage.is_lost ? 'lost' : null })) })
      return { previous }
    },
    onError: (_error, _variables, context) => {
      if (context?.previous) withViewTransition(() => { client.setQueryData(pipelineKey, context.previous) })
    },
    onSuccess: deal => {
      client.setQueryData<PipelineGroup[]>(pipelineKey, groups => groups ? placeDeal(groups, deal) : groups)
      void client.invalidateQueries({ queryKey: ['timeline', deal.contact_id] })
    },
    onSettled: () => { moving.current = false },
  })
  useEffect(() => {
    updateEdges()
    const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(updateEdges) : null
    if (boardRef.current) observer?.observe(boardRef.current)
    window.addEventListener('resize', updateEdges)
    return () => { observer?.disconnect(); window.removeEventListener('resize', updateEdges) }
  }, [pipeline.data, pack.data])
  function move(id: string, stageKey: string) {
    if (!canMove || moving.current || !pack.data?.pipeline.some(stage => stage.key === stageKey)) return
    const deal = pipeline.data?.flatMap(group => group.deals).find(item => item.id === id)
    if (!deal || deal.stage_key === stageKey) return
    moving.current = true
    mutation.mutate({ id, stageKey })
  }
  if (pipeline.isError || pack.isError) return <p role="alert">{errorMessage(pipeline.error || pack.error, t)}</p>
  if (!pipeline.data || !pack.data) return <p role="status">{t('pipeline.loading')}</p>
  const stages = [...(pack.data.pipeline ?? [])].sort((a, b) => a.order - b.order)
  const groups = stages.map(stage => ({ ...(pipeline.data.find(group => group.stage.key === stage.key) || { deals: [], total_cents: 0 }), stage }))
  const maxTotal = Math.max(0, ...groups.map(group => group.total_cents))
  return <>
    {mutation.isError && <p role="alert">{errorMessage(mutation.error, t)}</p>}
    <DndContext sensors={sensors} accessibility={{ screenReaderInstructions: { draggable: t('pipeline.dragInstructions') }, announcements: {
      onDragStart: () => t('pipeline.dragStarted'), onDragOver: () => undefined,
      onDragEnd: () => t('pipeline.dragEnded'), onDragCancel: () => t('pipeline.dragCancelled'),
    } }} onDragStart={({ active }) => setActiveDeal(groups.flatMap(group => group.deals).find(deal => deal.id === String(active.id)) ?? null)}
      onDragCancel={() => setActiveDeal(null)} onDragEnd={({ active, over }) => { setActiveDeal(null); if (over) move(String(active.id), String(over.id)) }}>
      <div ref={boardRef} onScroll={updateEdges} className="pipeline-board" aria-busy={mutation.isPending}>{groups.map(group => <Column key={group.stage.key} group={group} maxTotal={maxTotal} stages={stages} canMove={canMove} pending={mutation.isPending} onMove={move} />)}</div>
      <DragOverlay dropAnimation={null}>{activeDeal ? <DealOverlay deal={activeDeal} stages={stages} /> : null}</DragOverlay>
    </DndContext>
  </>
}
