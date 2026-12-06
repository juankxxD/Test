import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowUpRight, FileSearch, Info, Search, Sparkles } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Badge, Button, Card, Field, Input, SelectField, Textarea } from '../../components/ui'
import { api } from '../../lib/api'
import { formatDate, isPseudonym, VIEW_LABELS } from '../../lib/utils'
import type { ContentType, ViewName } from '../../types/api'

const searchSchema = z.object({
  subject_code: z.string().regex(/^P-[0-9a-f]{16}$/, 'Ingresa un código pseudónimo válido.'),
  query: z.string().trim().min(3, 'Escribe al menos 3 caracteres.').max(500),
  view: z.enum(['', 'front', 'left', 'back', 'right']),
  content_type: z.enum(['', 'observation', 'summary']),
})

type SearchValues = z.infer<typeof searchSchema>

export function SearchPage() {
  const status = useQuery({ queryKey: ['embedding-status'], queryFn: api.embeddings })
  const search = useMutation({
    mutationFn: (values: SearchValues) =>
      api.search({
        subject_code: values.subject_code,
        query: values.query,
        view: values.view ? (values.view as ViewName) : undefined,
        content_type: values.content_type
          ? (values.content_type as ContentType)
          : undefined,
        limit: 10,
      }),
  })
  const form = useForm<SearchValues>({
    resolver: zodResolver(searchSchema),
    defaultValues: {
      subject_code: '',
      query: '',
      view: '',
      content_type: '',
    },
  })
  const subject = form.watch('subject_code')

  const onSubmit = (values: SearchValues) => search.mutate(values)

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">PGVECTOR <span>·</span> MULTILINGUAL-E5-SMALL</div>
          <h1>Búsqueda semántica</h1>
          <p>Encuentra observaciones relacionadas dentro del historial de un solo sujeto.</p>
        </div>
        <Badge tone={status.data ? 'success' : status.isPending ? 'neutral' : 'warning'}>
          <Sparkles size={13} /> {status.data ? `${status.data.dimension}D local` : status.isPending ? 'Comprobando modelo' : 'No disponible'}
        </Badge>
      </div>

      <div className="search-layout">
        <Card className="search-form-card">
          <div className="section-heading"><div><span className="eyebrow">CONSULTA</span><h2>Buscar en observaciones</h2></div><FileSearch size={18} className="muted-icon" /></div>
          <form onSubmit={form.handleSubmit(onSubmit)} className="form-stack">
            <Field
              label="Sujeto pseudónimo"
              htmlFor="search-subject"
              hint="La búsqueda siempre queda limitada a este sujeto."
              error={form.formState.errors.subject_code?.message}
            >
              <Input
                id="search-subject"
                placeholder="P-0123456789abcdef"
                autoComplete="off"
                {...form.register('subject_code')}
              />
            </Field>
            <Field
              label="¿Qué observación quieres encontrar?"
              htmlFor="search-query"
              error={form.formState.errors.query?.message}
            >
              <Textarea
                id="search-query"
                placeholder="Ej. observaciones sobre la inclinación de hombros"
                rows={4}
                {...form.register('query')}
              />
            </Field>
            <div className="filter-grid">
              <div className="field">
                <label className="field-label" htmlFor="search-view">Perspectiva</label>
                <SelectField
                  id="search-view"
                  value={form.watch('view')}
                  onValueChange={(value) => form.setValue('view', value as SearchValues['view'])}
                  options={[
                    { value: '', label: 'Todas las vistas' },
                    { value: 'front', label: VIEW_LABELS.front },
                    { value: 'left', label: VIEW_LABELS.left },
                    { value: 'back', label: VIEW_LABELS.back },
                    { value: 'right', label: VIEW_LABELS.right },
                  ]}
                />
              </div>
              <div className="field">
                <label className="field-label" htmlFor="search-content-type">Contenido</label>
                <SelectField
                  id="search-content-type"
                  value={form.watch('content_type')}
                  onValueChange={(value) => form.setValue('content_type', value as SearchValues['content_type'])}
                  options={[
                    { value: '', label: 'Todos los tipos' },
                    { value: 'observation', label: 'Observaciones' },
                    { value: 'summary', label: 'Resúmenes' },
                  ]}
                />
              </div>
            </div>
            <Button type="submit" disabled={search.isPending || !isPseudonym(subject ?? '')}>
              <Search size={16} /> {search.isPending ? 'Buscando…' : 'Buscar observaciones'}
            </Button>
          </form>
          <div className="search-disclaimer"><Info size={15} /> La similitud textual no representa similitud clínica ni constituye un diagnóstico.</div>
        </Card>

        <div className="search-results-column">
          <Card className="search-status-card">
            <span className="stat-icon violet"><Sparkles size={19} /></span>
            <div>
              <span className="eyebrow">ÍNDICE DE OBSERVACIONES</span>
              <strong>{status.data?.ready ?? '—'} <small>documentos</small></strong>
              <span>{status.data?.model_name ?? 'Modelo local'}</span>
            </div>
            <div className="search-model-facts">
              <span>Dimensión <b>{status.data?.dimension ?? '—'}</b></span>
              <span>Pendientes <b>{status.data?.pending ?? '—'}</b></span>
            </div>
          </Card>

          {search.error ? <div className="inline-alert alert-error">{search.error.message}</div> : null}
          <Card className="results-card">
            <div className="section-heading"><div><span className="eyebrow">RESULTADOS</span><h2>{search.data ? `${search.data.count} coincidencias` : 'Coincidencias semánticas'}</h2></div>{search.data ? <Badge tone="neutral">{search.data.subject_code}</Badge> : null}</div>
            {!search.data && !search.isPending ? (
              <div className="empty-state compact-empty">
                <span className="empty-icon"><Search size={21} /></span>
                <strong>Realiza una búsqueda</strong>
                <p>Escribe un concepto y selecciona el sujeto para consultar sus observaciones indexadas.</p>
              </div>
            ) : search.isPending ? (
              <div className="empty-state compact-empty">Consultando el índice local…</div>
            ) : search.data?.items.length ? (
              <div className="semantic-results">
                {search.data.items.map((item, index) => (
                  <article className="semantic-result" key={`${item.evaluation_id}-${item.view}-${index}`}>
                    <div className="result-topline">
                      <Badge tone="info">{item.content_type === 'summary' ? 'Resumen' : 'Observación'}</Badge>
                      <span>{item.view ? VIEW_LABELS[item.view] : 'Evaluación'}</span>
                      <span className="result-similarity">{typeof item.similarity === 'number' ? `${Math.round(item.similarity * 100)}%` : 'Coincidencia'}</span>
                    </div>
                    <p>{item.text}</p>
                    <div className="result-footer">
                      <span>Evaluación {item.evaluation_version ? `v${item.evaluation_version}` : ''} · {formatDate(item.evaluated_at)}</span>
                      <a href={`/evaluations/${encodeURIComponent(String(item.session_id ?? item.evaluation_id))}`}>
                        Ver evaluación <ArrowUpRight size={14} />
                      </a>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <div className="empty-state compact-empty">
                <span className="empty-icon"><Search size={21} /></span>
                <strong>No encontramos coincidencias</strong>
                <p>Prueba con otros términos o revisa que el índice del sujeto tenga documentos disponibles.</p>
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  )
}
