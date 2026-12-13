<script setup lang="ts">
import { Bot, BookOpen, FileText, Send, Sparkles } from 'lucide-vue-next'
import { computed, onMounted, ref, watch } from 'vue'
import { api, errorText } from '../api/client'
import type { CopilotDraftResponse, CopilotDraftType, CopilotHistoryItem } from '../api/model'
import { kbCategoryLabels } from '../labels'
import Status from './Status.vue'

const props = defineProps<{
  elderId: string
  incidentId?: string
  family?: boolean
  canCareNote?: boolean
}>()
const emit = defineEmits<{ applyCareNote: [text: string] }>()

const history = ref<CopilotHistoryItem[]>([])
const loading = ref(false)
const sending = ref(false)
const error = ref('')
const question = ref('')
const draft = ref<CopilotDraftResponse | null>(null)
const draftBusy = ref(false)

const quickQuestions = computed(() => props.incidentId
  ? (props.family
    ? ['这次事件老人现在安全吗？', '结合慢病家里需要注意什么？', '如何帮老人做居家防滑排查？']
    : ['为什么判定这个风险等级？', '结合慢病现场搬动需要注意什么？', '近 7 天是否有跌倒前兆变化？'])
  : (props.family
    ? ['近期夜间活动或起夜有变化吗？', '结合慢病家里重点改哪里？', '如何生成居家自查清单？']
    : ['近 7 天前兆风险主要来自哪些信号？', '结合慢病和隐患优先排查什么？', '总结近期事件与处置重点']))

const draftButtons = computed<{ type: CopilotDraftType; label: string }[]>(() => {
  if (props.family) {
    return [
      { type: 'family_checklist', label: '生成居家自查清单' },
      { type: 'callback_script', label: '生成电话问候提纲' },
    ]
  }
  const items: { type: CopilotDraftType; label: string }[] = [
    { type: 'callback_script', label: '电话回访提纲' },
    { type: 'shift_handover', label: '交接班纪要' },
  ]
  if (props.incidentId && props.canCareNote) {
    items.unshift({ type: 'care_note', label: '生成处置备注' })
  }
  return items
})

async function loadHistory() {
  loading.value = true
  error.value = ''
  try {
    const res = await api.copilotHistory(props.elderId, props.incidentId)
    history.value = res.items
  } catch (cause) {
    error.value = errorText(cause)
  } finally {
    loading.value = false
  }
}

async function ask(text?: string) {
  const q = (text ?? question.value).trim()
  if (!q || sending.value) return
  sending.value = true
  error.value = ''
  if (!text) question.value = ''
  const optimisticId = 'local-' + Date.now()
  history.value.push({
    message_id: optimisticId,
    role: 'user',
    content: q,
    evidence_points: [],
    knowledge_citations: [],
    suggested_followups: [],
    model_meta: {},
    created_at: new Date().toISOString(),
  })
  try {
    const res = await api.copilotChat(props.elderId, {
      question: q,
      incident_id: props.incidentId,
    })
    history.value.push({
      message_id: res.message_id,
      role: 'assistant',
      content: res.answer,
      evidence_points: res.evidence_points,
      knowledge_citations: res.knowledge_citations,
      suggested_followups: res.suggested_followups,
      model_meta: res.model_meta,
      created_at: res.created_at,
    })
  } catch (cause) {
    history.value = history.value.filter(m => m.message_id !== optimisticId)
    if (!text) question.value = q
    error.value = errorText(cause)
  } finally {
    sending.value = false
  }
}

async function makeDraft(draftType: CopilotDraftType) {
  if (draftBusy.value) return
  draftBusy.value = true
  error.value = ''
  try {
    draft.value = await api.copilotDraft(props.elderId, {
      draft_type: draftType,
      incident_id: props.incidentId,
    })
  } catch (cause) {
    error.value = errorText(cause)
  } finally {
    draftBusy.value = false
  }
}

watch(() => [props.elderId, props.incidentId], () => { void loadHistory() })
onMounted(() => { void loadHistory() })
</script>
<template>
  <section class="panel copilot-panel">
    <div class="panel-head">
      <div class="panel-title-icon">
        <span class="stat-icon tone-blue"><Bot :size="19" /></span>
        <div>
          <h2>AI 照护副驾驶</h2>
          <p>严格隔离当前老人上下文 · 循证追问与一键生成照护文书</p>
        </div>
      </div>
      <Status tone="violet"><Sparkles :size="13" /> MaaS 深度推理</Status>
    </div>

    <div class="chip-row quick-prompts">
      <button v-for="q in quickQuestions" :key="q" class="chip-btn" :disabled="sending" @click="ask(q)">{{ q }}</button>
    </div>

    <div v-if="error" class="notice error" role="alert">{{ error }}</div>

    <div class="copilot-stream">
      <p v-if="loading && !history.length" class="muted">正在加载会话记录…</p>
      <p v-else-if="!history.length" class="muted">可点击上方快捷问题，或输入您想了解的老人状态、慢病禁忌与处置要点。</p>
      <article v-for="msg in history" :key="msg.message_id" class="copilot-msg" :class="msg.role">
        <div class="msg-bubble">
          <p>{{ msg.content }}</p>
          <ul v-if="msg.evidence_points?.length" class="evidence-list">
            <li v-for="pt in msg.evidence_points" :key="pt">{{ pt }}</li>
          </ul>
          <div v-if="msg.knowledge_citations?.length" class="kb-citations">
            <span v-for="c in msg.knowledge_citations" :key="c.kb_id" class="kb-pill static">
              <BookOpen :size="12" /> [{{ kbCategoryLabels[c.category] ?? c.category }}] {{ c.title }}
            </span>
          </div>
          <div v-if="msg.suggested_followups?.length" class="chip-row followups">
            <button v-for="f in msg.suggested_followups" :key="f" class="chip-btn small" :disabled="sending" @click="ask(f)">{{ f }}</button>
          </div>
        </div>
      </article>
    </div>

    <form class="copilot-input" @submit.prevent="ask()">
      <input v-model="question" maxlength="500" placeholder="围绕当前老人状态提问（严禁输入身份证/手机号/照片链接）" :disabled="sending" />
      <button class="btn primary btn-small" type="submit" :disabled="sending || !question.trim()">
        <Send :size="14" /> {{ sending ? '思考中…' : '发送' }}
      </button>
    </form>

    <div class="draft-toolbar">
      <span class="muted"><FileText :size="14" /> 一键草稿：</span>
      <button v-for="btn in draftButtons" :key="btn.type" class="btn btn-small" :disabled="draftBusy" @click="makeDraft(btn.type)">
        {{ btn.label }}
      </button>
    </div>

    <div v-if="draft" class="draft-box">
      <div class="draft-head">
        <strong>{{ draft.title }}</strong>
        <button v-if="draft.draft_type === 'care_note' && canCareNote" class="btn primary btn-small" @click="emit('applyCareNote', draft.content)">
          填入处置备注
        </button>
      </div>
      <p class="draft-content">{{ draft.content }}</p>
      <ul v-if="draft.checklist?.length" class="draft-checklist">
        <li v-for="item in draft.checklist" :key="item">☐ {{ item }}</li>
      </ul>
    </div>
  </section>
</template>
