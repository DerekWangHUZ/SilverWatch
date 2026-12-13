<script setup lang="ts">
import { Edit3, HeartPulse, Home, Save, ShieldAlert, X } from 'lucide-vue-next'
import { reactive, ref, watch } from 'vue'
import { api, errorText } from '../api/client'
import type { ElderHealthProfile } from '../api/model'
import Status from './Status.vue'

const props = defineProps<{
  elderId: string
  profile?: ElderHealthProfile
  editable?: boolean
  family?: boolean
}>()
const emit = defineEmits<{ updated: [profile: ElderHealthProfile] }>()

const editing = ref(false)
const saving = ref(false)
const error = ref('')
const form = reactive({
  chronicText: '',
  mobilityAid: '无',
  fallHistory: 0,
  hazardsText: '',
  careNotes: '',
  emergencyHint: '',
})

function syncForm() {
  const p = props.profile
  form.chronicText = (p?.chronic_conditions ?? []).join('、')
  form.mobilityAid = p?.mobility_aid || '无'
  form.fallHistory = p?.fall_history_90d ?? 0
  form.hazardsText = (p?.home_hazards ?? []).join('、')
  form.careNotes = p?.care_notes || ''
  form.emergencyHint = p?.emergency_contact_hint || ''
}
watch(() => props.profile, syncForm, { immediate: true })

const splitTags = (text: string) =>
  text.split(/[、,，;；\n]+/).map(s => s.trim()).filter(Boolean).slice(0, 12)

async function save() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    const updated = await api.updateProfile(props.elderId, {
      chronic_conditions: splitTags(form.chronicText),
      mobility_aid: form.mobilityAid.trim() || '无',
      fall_history_90d: Math.max(0, Math.min(50, Number(form.fallHistory) || 0)),
      home_hazards: splitTags(form.hazardsText),
      care_notes: form.careNotes.trim(),
      emergency_contact_hint: form.emergencyHint.trim(),
    })
    editing.value = false
    emit('updated', updated)
  } catch (cause) {
    error.value = errorText(cause)
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <section class="panel profile-card">
    <div class="panel-head">
      <div class="panel-title-icon">
        <span class="stat-icon tone-violet"><HeartPulse :size="19" /></span>
        <div>
          <h2>健康与居家画像</h2>
          <p>个体化 AI 推理与适老干预依据</p>
        </div>
      </div>
      <div class="button-row">
        <Status v-if="profile?.fall_history_90d" tone="amber">90天跌倒 {{ profile.fall_history_90d }} 次</Status>
        <button v-if="editable && !editing" class="btn btn-small" @click="syncForm(); editing = true">
          <Edit3 :size="14" /> 编辑画像
        </button>
      </div>
    </div>

    <div v-if="error" class="notice error" role="alert">{{ error }}</div>

    <form v-if="editing" class="profile-form" @submit.prevent="save">
      <div class="profile-grid">
        <label>慢病史（顿号或逗号分隔）<input v-model="form.chronicText" placeholder="如：骨质疏松、高血压" /></label>
        <label>助行辅具<input v-model="form.mobilityAid" maxlength="32" placeholder="如：单手拐杖 / 助行器 / 无" /></label>
        <label>近 90 天跌倒次数<input v-model.number="form.fallHistory" type="number" min="0" max="50" /></label>
        <label>居家隐患（顿号或逗号分隔）<input v-model="form.hazardsText" placeholder="如：夜间走廊无感应灯、卫生间无扶手" /></label>
      </div>
      <label>照护备注（仅照护端可见，禁填手机号/地址）<textarea v-model="form.careNotes" rows="2" maxlength="500" /></label>
      <label>应急响应提示<input v-model="form.emergencyHint" maxlength="120" placeholder="如：子女同城约 20 分钟可达" /></label>
      <div class="button-row">
        <button class="btn primary btn-small" type="submit" :disabled="saving"><Save :size="14" /> {{ saving ? '保存中…' : '保存画像' }}</button>
        <button class="btn btn-small" type="button" :disabled="saving" @click="editing = false; error = ''"><X :size="14" /> 取消</button>
      </div>
    </form>

    <div v-else class="profile-view">
      <div class="tag-group">
        <span class="tag-label"><HeartPulse :size="14" /> 慢病史</span>
        <div class="chip-row">
          <span v-for="item in profile?.chronic_conditions ?? []" :key="item" class="chip chip-blue">{{ item }}</span>
          <span v-if="!profile?.chronic_conditions?.length" class="muted">暂无记录</span>
        </div>
      </div>
      <div class="tag-group">
        <span class="tag-label"><Home :size="14" /> 居家隐患</span>
        <div class="chip-row">
          <span v-for="item in profile?.home_hazards ?? []" :key="item" class="chip chip-amber">{{ item }}</span>
          <span v-if="!profile?.home_hazards?.length" class="muted">暂无明显隐患记录</span>
        </div>
      </div>
      <dl class="mini-grid">
        <div><dt>助行辅具</dt><dd>{{ profile?.mobility_aid || '无' }}</dd></div>
        <div><dt>90天跌倒史</dt><dd>{{ profile?.fall_history_90d ?? 0 }} 次</dd></div>
        <div v-if="profile?.emergency_contact_hint"><dt>应急响应</dt><dd>{{ profile.emergency_contact_hint }}</dd></div>
        <div v-if="!family && profile?.care_notes"><dt><ShieldAlert :size="13" /> 照护备注</dt><dd>{{ profile.care_notes }}</dd></div>
      </dl>
    </div>
  </section>
</template>
