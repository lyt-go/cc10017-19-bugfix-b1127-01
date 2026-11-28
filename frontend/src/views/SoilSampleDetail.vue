<template>
  <section class="page sample-detail" data-testid="sample-detail">
    <header class="page-head">
      <div>
        <h2>土样详情 {{ sample?.['样品编号'] ?? '' }}</h2>
        <p class="page-desc">
          归属判定以可核的取样关系为基础；没有凭据的同名孔号条目不会被任何工程直接领取。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/ownership">返回归属工作台</RouterLink>
      </div>
    </header>

    <p v-if="errorMsg" class="error-text" data-testid="detail-error">{{ errorMsg }}</p>
    <p v-if="!sample && !errorMsg" class="empty-state">加载中…</p>

    <template v-if="sample">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">归属状态</span>
          <strong class="stat-value" :class="`own-${sample['归属状态']}`" data-testid="ownership-status">
            {{ sample['归属状态'] }}
          </strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">核验工程</span>
          <strong class="stat-value" data-testid="ownership-project">
            {{ sample['所属项目'] || '未归属' }}
          </strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">归属钻孔键</span>
          <strong class="stat-value" data-testid="ownership-borehole-key">
            {{ sample['归属钻孔键'] || '—' }}
          </strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">可送检</span>
          <strong class="stat-value">{{ sample['可送检'] ? '是' : '否' }}</strong>
        </article>
      </div>

      <section class="panel">
        <h3>样品信息</h3>
        <dl class="kv">
          <div><dt>样品编号</dt><dd>{{ sample['样品编号'] }}</dd></div>
          <div><dt>旧孔号</dt><dd>{{ sample['旧孔号'] || '—' }}</dd></div>
          <div><dt>取样钻孔</dt><dd>{{ sample['取样钻孔'] }}</dd></div>
          <div><dt>取样深度(m)</dt><dd>{{ sample['取样深度(m)'] }}</dd></div>
          <div><dt>样品类型</dt><dd>{{ sample['样品类型'] || '—' }}</dd></div>
          <div><dt>当前状态</dt><dd>{{ sample.status }}</dd></div>
        </dl>
        <p class="hint" data-testid="ownership-note">{{ sample['归属']['说明'] }}</p>
        <p v-if="sample['归属']['候选工程'].length" class="hint">
          同号孔候选工程：{{ sample['归属']['候选工程'].join('、') }}
          （仅表示存在同号孔，不代表该样品属于其中任一工程）
        </p>
        <table v-if="sample['归属']['证据'].length" class="data-table">
          <thead>
            <tr><th>凭据编号</th><th>凭据类型</th><th>工程</th><th>钻孔</th><th>记录日期</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in sample['归属']['证据']" :key="item.id">
              <td>{{ item['记录编号'] }}</td>
              <td>{{ item['记录类型'] }}</td>
              <td>{{ item['项目编号'] }}</td>
              <td>{{ item['钻孔编号'] }}</td>
              <td>{{ item['记录日期'] }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="panel" data-testid="receipt-panel">
        <h3>归属核对回执</h3>
        <p v-if="!sample['回执']" class="empty-state">尚未发起归属核对</p>
        <template v-else>
          <dl class="kv">
            <div><dt>回执编号</dt><dd data-testid="receipt-code">{{ sample['回执']['回执编号'] }}</dd></div>
            <div><dt>回执类型</dt><dd>{{ sample['回执']['申请类型'] }}</dd></div>
            <div><dt>核验状态</dt><dd data-testid="receipt-verify-status">{{ sample['回执']['核验状态'] }}</dd></div>
            <div><dt>核验工程</dt><dd data-testid="receipt-project">{{ sample['回执']['核验工程'] || '—' }}</dd></div>
            <div><dt>核验钻孔</dt><dd>{{ sample['回执']['归属钻孔键'] || '—' }}</dd></div>
            <div><dt>是否可办理</dt><dd data-testid="receipt-processable">{{ sample['回执']['是否可办理'] ? '是' : '否' }}</dd></div>
            <div>
              <dt>原回执是否可续办</dt>
              <dd data-testid="receipt-continuable">
                {{ continuableText(sample['回执']['是否可续办']) }}
              </dd>
            </div>
            <div>
              <dt>正式接件送检编号</dt>
              <dd data-testid="receipt-formal">
                {{ sample['回执']['正式接件送检编号'] || '—' }}
              </dd>
            </div>
          </dl>
          <p class="hint">{{ sample['回执']['说明'] }}</p>
        </template>
      </section>

      <section class="panel">
        <h3>送检单</h3>
        <p v-if="!sample['送检单列表'].length" class="empty-state">暂无送检单</p>
        <table v-else class="data-table" data-testid="delivery-table">
          <thead>
            <tr><th>送检编号</th><th>申请工程</th><th>核验工程</th><th>状态</th><th>可接件</th><th>正式接件</th><th>说明</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in sample['送检单列表']" :key="item.id">
              <td>{{ item['送检编号'] }}</td>
              <td>{{ item['申请工程'] || '—' }}</td>
              <td>{{ item['核验工程'] || '—' }}</td>
              <td>{{ item['状态'] }}</td>
              <td>{{ item['可接件'] ? '是' : '否' }}</td>
              <td>{{ item['正式接件'] ? '是' : '否' }}</td>
              <td>{{ item['说明'] }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="panel" data-testid="action-panel">
        <h3>办理</h3>
        <div class="action-grid">
          <div class="action-card">
            <h4>归属核对</h4>
            <label>申请工程<input v-model="forms.verify.project" data-testid="verify-project" placeholder="PROJ-0002" /></label>
            <button class="btn primary" type="button" data-testid="do-verify" @click="run('归属核对', { 申请工程: forms.verify.project })">核对</button>
          </div>
          <div class="action-card">
            <h4>复核通知</h4>
            <p class="hint">缺证历史留样可向采样单位请求补凭据。</p>
            <label>申请工程<input v-model="forms.notice.project" data-testid="notice-project" placeholder="可留空" /></label>
            <button class="btn" type="button" data-testid="do-notice" @click="run('复核通知', { 申请工程: forms.notice.project })">发复核通知</button>
          </div>
          <div class="action-card">
            <h4>送检登记</h4>
            <label>申请工程<input v-model="forms.deliver.project" data-testid="deliver-project" placeholder="PROJ-0002" /></label>
            <button class="btn" type="button" data-testid="do-deliver" @click="run('送检登记', { 申请工程: forms.deliver.project })">登记送检</button>
          </div>
          <div class="action-card">
            <h4>接收样品</h4>
            <label>送检编号<input v-model="forms.receive.delivery" data-testid="receive-delivery" placeholder="留空则取唯一正式接件" /></label>
            <button class="btn" type="button" data-testid="do-receive" @click="run('接收样品', { 送检编号: forms.receive.delivery })">试验室接件</button>
          </div>
          <div class="action-card wide">
            <h4>补原始采样记录</h4>
            <p class="hint">补录后回执会重新核验，错工程的原回执不会被续用。</p>
            <div class="action-inputs">
              <label>项目编号<input v-model="forms.supplement.project" data-testid="supplement-project" placeholder="PROJ-0002" /></label>
              <label>钻孔编号<input v-model="forms.supplement.borehole" data-testid="supplement-borehole" placeholder="ZK-A1" /></label>
              <label>记录编号<input v-model="forms.supplement.record" data-testid="supplement-record" placeholder="CY-BU-001" /></label>
            </div>
            <button
              class="btn"
              type="button"
              data-testid="do-supplement"
              @click="run('补采样记录', {
                项目编号: forms.supplement.project,
                钻孔编号: forms.supplement.borehole,
                记录编号: forms.supplement.record,
              })"
            >
              补录采样记录
            </button>
          </div>
        </div>
        <p v-if="message" class="result-text" data-testid="action-message">{{ message }}</p>
      </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'

import { runAction } from '@/api/backend-service'
import { fetchJson } from '@/api/client'

const route = useRoute()
const sampleId = Number(route.params.id)
const sample = ref<any>(null)
const errorMsg = ref('')
const message = ref('')
const forms = reactive({
  verify: { project: '' },
  notice: { project: '' },
  deliver: { project: '' },
  receive: { delivery: '' },
  supplement: { project: '', borehole: '', record: '' },
})

function continuableText(value: boolean | null) {
  if (value === true) return '是'
  if (value === false) return '否'
  return '待核验'
}

async function reload() {
  try {
    sample.value = await fetchJson(`/api/ownership/samples/${sampleId}`)
    errorMsg.value = ''
  } catch (error) {
    errorMsg.value = error instanceof Error ? error.message : '样品详情读取失败'
  }
}

async function run(action: string, values: Record<string, string>) {
  message.value = ''
  try {
    const payload = Object.fromEntries(
      Object.entries(values).filter(([, value]) => String(value ?? '').trim() !== ''),
    )
    const result = await runAction('soil_sample', sampleId, action, payload)
    message.value = result.message
    await reload()
  } catch (error) {
    message.value = error instanceof Error ? error.message : '操作失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px 16px; margin-bottom: 14px; }
.panel h3 { margin: 0 0 10px; font-size: 15px; }
.kv { display: grid; grid-template-columns: repeat(4, minmax(140px, 1fr)); gap: 8px 16px; margin: 0; }
.kv dt { font-size: 12px; color: var(--muted); }
.kv dd { margin: 2px 0 8px; font-size: 13px; }
.hint { color: var(--muted); font-size: 12px; margin: 6px 0; }
.own-已核验 { color: #15803d; }
.own-缺证 { color: #b45309; }
.own-未核验 { color: #b45309; }
.own-争议 { color: #b42318; }
.action-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }
.action-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; }
.action-card h4 { margin: 0; font-size: 13px; }
.action-card label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.action-card input { padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
.action-card.wide { grid-column: 1 / -1; }
.action-inputs { display: flex; flex-wrap: wrap; gap: 10px; }
.result-text { margin-top: 10px; font-size: 13px; color: #1f2937; background: #f1f5f9; border-radius: 6px; padding: 8px 10px; }
</style>
