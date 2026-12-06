import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Bot,
  MessageCircle,
  Plus,
  Send,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  Field,
  Input,
  SelectField,
  Textarea,
} from '../../components/ui'
import { api } from '../../lib/api'
import { formatDate, isPseudonym, VIEW_LABELS } from '../../lib/utils'
import type {
  AssistantConversationSummary,
  AssistantMessage,
} from '../../types/api'

const chatSchema = z.object({
  subject_code: z.string().regex(/^P-[0-9a-f]{16}$/, 'Ingresa un código pseudónimo válido.'),
  question: z.string().trim().min(2, 'Escribe al menos 2 caracteres.').max(2000),
})

type ChatValues = z.infer<typeof chatSchema>

export function AssistantPage() {
  const queryClient = useQueryClient()
  const [activeConversation, setActiveConversation] = useState('')
  const [contextEvaluation, setContextEvaluation] = useState('')
  const [deleteTarget, setDeleteTarget] = useState<AssistantConversationSummary | null>(null)
  const form = useForm<ChatValues>({
    resolver: zodResolver(chatSchema),
    defaultValues: { subject_code: '', question: '' },
  })
  const subjectCode = form.watch('subject_code') ?? ''
  const validSubject = isPseudonym(subjectCode.trim())

  const status = useQuery({ queryKey: ['assistant-status'], queryFn: api.assistantStatus })
  const evaluations = useQuery({
    queryKey: ['evaluations', 'assistant'],
    queryFn: () => api.evaluationPage(100, 0),
    enabled: validSubject,
  })
  const conversations = useQuery({
    queryKey: ['assistant-conversations', subjectCode],
    queryFn: () => api.conversations(subjectCode),
    enabled: validSubject,
  })
  const conversation = useQuery({
    queryKey: ['assistant-conversation', activeConversation, subjectCode],
    queryFn: () => api.conversation(activeConversation, subjectCode),
    enabled: validSubject && Boolean(activeConversation),
  })
  const chat = useMutation({
    mutationFn: (values: ChatValues) =>
      api.chat({
        subject_code: values.subject_code,
        question: values.question,
        evaluation_id: contextEvaluation || undefined,
        conversation_id: activeConversation || undefined,
      }),
    onSuccess: async (result) => {
      setActiveConversation(result.conversation_id)
      form.setValue('question', '')
      await queryClient.invalidateQueries({
        queryKey: ['assistant-conversations', subjectCode],
      })
      await queryClient.invalidateQueries({
        queryKey: ['assistant-conversation', result.conversation_id, subjectCode],
      })
    },
  })
  const deleteConversation = useMutation({
    mutationFn: (id: string) => api.deleteConversation(id, subjectCode),
    onSuccess: async (_, id) => {
      if (activeConversation === id) setActiveConversation('')
      setDeleteTarget(null)
      await queryClient.invalidateQueries({
        queryKey: ['assistant-conversations', subjectCode],
      })
    },
  })

  useEffect(() => {
    setActiveConversation('')
    setContextEvaluation('')
  }, [subjectCode])

  const subjectEvaluations =
    (evaluations.data?.items ?? []).filter(
      (item) => item.subject_code === subjectCode && item.evaluation_id,
    )
  const messages = conversation.data?.messages ?? []

  const onSubmit = (values: ChatValues) => chat.mutate(values)

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">RAG LOCAL <span>·</span> OLLAMA</div>
          <h1>Asistente de evaluaciones</h1>
          <p>Consulta observaciones y métricas registradas con contexto aislado por sujeto.</p>
        </div>
        <Badge tone={status.data?.available ? 'success' : status.isPending ? 'neutral' : 'warning'}>
          <span className="badge-dot" /> {status.data?.available ? `${status.data.model ?? 'Modelo local'} listo` : status.isPending ? 'Comprobando Ollama' : 'Proveedor no disponible'}
        </Badge>
      </div>

      <div className="assistant-safety"><ShieldCheck size={18} /><div><strong>Asistente local, sin diagnóstico</strong><span>Las respuestas deben basarse en fuentes registradas. El pseudónimo limita el contexto, pero no es autenticación.</span></div></div>
      {status.isError ? <div className="inline-alert alert-warning">{status.error.message}</div> : null}
      {chat.error ? <div className="inline-alert alert-error">{chat.error.message}</div> : null}

      <div className="assistant-layout">
        <aside className="assistant-sidebar">
          <Card className="assistant-context-card">
            <div className="section-heading"><div><span className="eyebrow">CONTEXTO CONTROLADO</span><h2>Selecciona sujeto</h2></div></div>
            <form onSubmit={(event) => event.preventDefault()} className="form-stack">
              <Field label="Código pseudónimo" htmlFor="assistant-subject" error={form.formState.errors.subject_code?.message}>
                <Input
                  id="assistant-subject"
                  placeholder="P-0123456789abcdef"
                  autoComplete="off"
                  {...form.register('subject_code')}
                />
              </Field>
              <div className="field">
                <label className="field-label" htmlFor="assistant-evaluation">Evaluación concreta (opcional)</label>
                <SelectField
                  id="assistant-evaluation"
                  value={contextEvaluation}
                  onValueChange={setContextEvaluation}
                  options={[
                    { value: '', label: 'Usar historial reciente' },
                    ...subjectEvaluations.map((item) => ({
                      value: item.evaluation_id!,
                      label: `${formatDate(item.evaluated_at ?? item.created_at)} · v${item.evaluation_version ?? 1}`,
                    })),
                  ]}
                  disabled={!validSubject || evaluations.isPending}
                />
              </div>
            </form>
            <div className="context-divider" />
            <div className="conversation-list-heading"><strong>Conversaciones</strong><span>{conversations.data?.items.length ?? 0}</span></div>
            {!validSubject ? (
              <div className="conversation-empty">Ingresa un pseudónimo para consultar su historial.</div>
            ) : conversations.isPending ? (
              <div className="conversation-empty">Cargando conversaciones…</div>
            ) : conversations.isError ? (
              <div className="conversation-empty conversation-error">{conversations.error.message}</div>
            ) : conversations.data?.items.length ? (
              <div className="conversation-list">
                {conversations.data.items.map((item) => (
                  <button
                    className={`conversation-link${activeConversation === item.conversation_id ? ' active' : ''}`}
                    key={item.conversation_id}
                    type="button"
                    onClick={() => setActiveConversation(item.conversation_id)}
                  >
                    <MessageCircle size={16} />
                    <span><strong>Conversación</strong><small>{formatDate(item.updated_at)}</small></span>
                  </button>
                ))}
              </div>
            ) : (
              <div className="conversation-empty">No hay conversaciones guardadas para este sujeto.</div>
            )}
            {activeConversation ? (
              <Button
                className="full-width"
                variant="ghost"
                onClick={() => {
                  const target = conversations.data?.items.find((item) => item.conversation_id === activeConversation)
                  if (target) setDeleteTarget(target)
                }}
              >
                <Trash2 size={15} /> Eliminar conversación
              </Button>
            ) : null}
          </Card>
          <Card className="assistant-model-card">
            <span className="assistant-model-icon"><Bot size={19} /></span>
            <div><span>PROVEEDOR LOCAL</span><strong>{status.data?.model ?? 'Ollama'}</strong><small>{status.data?.message ?? 'Estado sin consultar'}</small></div>
          </Card>
        </aside>

        <Card className="chat-card">
          <div className="chat-header">
            <div className="chat-avatar"><Bot size={20} /></div>
            <div><strong>Asistente Posture AI</strong><span><i /> Contexto local y acotado</span></div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setActiveConversation('')
                form.setValue('question', '')
              }}
            >
              <Plus size={15} /> Nueva conversación
            </Button>
          </div>
          <div className="chat-transcript" aria-live="polite">
            {!messages.length ? (
              <div className="chat-welcome">
                <span><Bot size={25} /></span>
                <h2>¿Qué quieres revisar?</h2>
                <p>Pregunta por datos registrados, observaciones o evolución histórica. Las respuestas incluyen referencias disponibles.</p>
                <div className="suggestion-list">
                  <button type="button" onClick={() => form.setValue('question', '¿Qué observaciones se registraron?')}>¿Qué observaciones se registraron?</button>
                  <button type="button" onClick={() => form.setValue('question', '¿Cómo cambiaron las métricas entre evaluaciones?')}>¿Cómo cambiaron las métricas?</button>
                </div>
              </div>
            ) : (
              <div className="message-list">
                {messages.map((message, index) => (
                  <MessageBubble key={`${message.role}-${index}`} message={message} />
                ))}
                {chat.isPending ? (
                  <div className="message-row assistant-message"><span className="message-avatar"><Bot size={16} /></span><div className="message-bubble assistant-bubble typing"><i /><i /><i /></div></div>
                ) : null}
              </div>
            )}
          </div>
          {conversation.isError ? <div className="inline-alert alert-error">{conversation.error.message}</div> : null}
          <form className="chat-composer" onSubmit={form.handleSubmit(onSubmit)}>
            <Field label="Tu pregunta" htmlFor="assistant-question" error={form.formState.errors.question?.message}>
              <Textarea
                id="assistant-question"
                rows={3}
                maxLength={2000}
                placeholder={validSubject ? 'Escribe una pregunta sobre la información registrada…' : 'Primero ingresa el pseudónimo del sujeto…'}
                disabled={!validSubject || chat.isPending}
                {...form.register('question')}
              />
            </Field>
            <div className="composer-footer">
              <span>{validSubject ? `Contexto: ${subjectEvaluations.length} evaluaciones vigentes` : 'Sin sujeto seleccionado'}</span>
              <Button type="submit" disabled={!validSubject || chat.isPending}>
                <Send size={15} /> Enviar
              </Button>
            </div>
          </form>
          <div className="chat-disclaimer">El asistente puede equivocarse. Verifica las referencias; no ofrece diagnósticos ni recomendaciones clínicas.</div>
        </Card>
      </div>
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null)
        }}
        title="Eliminar conversación"
        description="Se eliminarán los mensajes y referencias persistidos de esta conversación."
        confirmLabel={deleteConversation.isPending ? 'Eliminando…' : 'Eliminar'}
        destructive
        onConfirm={() => {
          if (deleteTarget) deleteConversation.mutate(deleteTarget.conversation_id)
        }}
      />
    </div>
  )
}

function MessageBubble({ message }: { message: AssistantMessage }) {
  const isAssistant = message.role === 'assistant'
  return (
    <div className={`message-row${isAssistant ? ' assistant-message' : ' user-message'}`}>
      {isAssistant ? <span className="message-avatar"><Bot size={16} /></span> : null}
      <div className={`message-bubble${isAssistant ? ' assistant-bubble' : ' user-bubble'}`}>
        <p>{message.content}</p>
        {message.references?.length ? (
          <div className="message-references">
            <span>Fuentes</span>
            {message.references.map((reference, index) => (
              <span className="reference-chip" key={`${reference.evaluation_id}-${index}`}>
                {reference.source_label ?? reference.metric ?? reference.source_type ?? 'Registro'}
                {reference.view ? ` · ${VIEW_LABELS[reference.view]}` : ''}
              </span>
            ))}
          </div>
        ) : null}
      </div>
      {!isAssistant ? <span className="message-avatar user-avatar">Tú</span> : null}
    </div>
  )
}
