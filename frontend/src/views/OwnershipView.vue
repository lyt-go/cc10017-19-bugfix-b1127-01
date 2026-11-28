<template>
  <section class="page" data-testid="ownership-page">
    <header class="page-head">
      <div>
        <h2>土样归属核验</h2>
        <p class="page-desc">
          钻孔编号只在工程内唯一。这里按「工程 + 钻孔」展示土样归属，只有凭可核取样关系确认的样品才能送检；
          缺证历史留样保留旧孔号供原号调阅，但不会被任一工程直接领取。
        </p>
      </div>
      <button class="btn" type="button" data-testid="ownership-refresh" @click="reload">刷新</button>
    </header>

    <p v-if="errorMsg" class="error-text" data-testid="ownership-error">{{ errorMsg }}</p>

    <section class="panel" data-testid="missing-panel">
      <h3>缺证 / 待核验样品（{{ unverified.length }}）</h3>
      <p v-if="!unverified.length" class="empty-state">没有缺证样品</p>
      <table v-else class="data-table">
        <thead>
          <tr><th>样品编号</th><th>旧孔号</th><th>归属状态</th><th>同号候选工程</th><th>回执</th><th>说明</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in unverified" :key="item.样品ID" :data-testid="`missing-${item.样品ID}`">
            <td>{{ item.样品编号 }}</td>
            <td>{{ item.旧孔号 || item.取样钻孔 }}</td>
            <td>{{ item.归属状态 }}</td>
            <td>{{ item.候选工程.join('、') || '—' }}</td>
            <td>{{ item.回执 ? `${item.回执.回执编号}（${item.回执.核验状态}）` : '—' }}</td>
            <td>{{ item.说明 }}</td>
            <td><RouterLink class="link" :to="`/soil_sample/${item.样品ID}`">详情 / 发复核通知</RouterLink></td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-for="project in projects" :key="project.项目编号" class="panel" :data-testid="`project-${project.项目编号}`">
      <h3>{{ project.项目名称 }}（{{ project.项目编号 }}）</h3>
      <div v-for="hole in project.钻孔" :key="hole.归属钻孔键" class="hole-block" :data-testid="`hole-${hole.归属钻孔键}`">
        <header class="hole-head">
          <strong>钻孔 {{ hole.钻孔编号 }}</strong>
          <span class="hint">归属键 {{ hole.归属钻孔键 }} · 深 {{ hole['钻孔深度(m)'] }}m · {{ hole.status }}</span>
        </header>
        <p v-if="!hole.土样.length" class="empty-state">该工程此孔暂无可凭此送检的土样</p>
        <table v-else class="data-table">
          <thead>
            <tr><th>样品编号</th><th>归属状态</th><th>回执</th><th>送检单</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="sample in hole.土样" :key="sample.样品编号">
              <td>{{ sample.样品编号 }}</td>
              <td>{{ sample.归属状态 }}</td>
              <td>{{ sample.回执 ? `${sample.回执.回执编号}（${sample.回执.核验状态}）` : '—' }}</td>
              <td>{{ sample.送检单 ? `${sample.送检单.送检编号}（${sample.送检单.状态}）` : '—' }}</td>
              <td><RouterLink class="link" :to="`/soil_sample/${sample.样品ID}`">查看详情</RouterLink></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel">
      <h3>按旧孔号原号调阅</h3>
      <form class="lookup" @submit.prevent="lookup">
        <input v-model="holeNo" data-testid="old-hole-input" placeholder="旧孔号，例如 ZK-A1" />
        <button class="btn" type="submit" data-testid="old-hole-query">调阅</button>
      </form>
      <p class="hint">{{ lookupNote }}</p>
      <table v-if="lookupItems.length" class="data-table" data-testid="old-hole-result">
        <thead>
          <tr><th>样品编号</th><th>旧孔号</th><th>归属状态</th><th>所属项目</th><th>可用于送检</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in lookupItems" :key="item.样品ID">
            <td>{{ item.样品编号 }}</td>
            <td>{{ item.旧孔号 }}</td>
            <td>{{ item.归属状态 }}</td>
            <td>{{ item.所属项目 || '未归属' }}</td>
            <td>{{ item.可用于送检 ? '是' : '否' }}</td>
            <td><RouterLink class="link" :to="`/soil_sample/${item.样品ID}`">查看详情</RouterLink></td>
          </tr>
        </tbody>
      </table>
    </section>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  loadOwnershipProjects,
  loadUnverifiedSamples,
  type OwnershipProject,
  type UnverifiedSample,
} from '@/api/backend-service'
import { fetchJson } from '@/api/client'

type LookupItem = {
  样品ID: number
  样品编号: string
  旧孔号: string
  归属状态: string
  所属项目: string
  可用于送检: boolean
}

const projects = ref<OwnershipProject[]>([])
const unverified = ref<UnverifiedSample[]>([])
const errorMsg = ref('')
const holeNo = ref('ZK-A1')
const lookupItems = ref<LookupItem[]>([])
const lookupNote = ref('')

async function reload() {
  errorMsg.value = ''
  try {
    const [projectData, missing] = await Promise.all([
      loadOwnershipProjects(),
      loadUnverifiedSamples(),
    ])
    projects.value = projectData.projects
    unverified.value = missing.items
  } catch (error) {
    errorMsg.value = error instanceof Error ? error.message : '归属工作台读取失败'
  }
}

async function lookup() {
  lookupNote.value = ''
  try {
    const data = await fetchJson<{ items: LookupItem[]; note: string }>(
      `/api/ownership/old-hole/${encodeURIComponent(holeNo.value.trim())}`,
    )
    lookupItems.value = data.items
    lookupNote.value = data.note
  } catch (error) {
    lookupItems.value = []
    lookupNote.value = error instanceof Error ? error.message : '旧孔号调阅失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px 16px; margin-bottom: 14px; }
.panel h3 { margin: 0 0 10px; font-size: 15px; }
.hole-block { border-left: 3px solid var(--brand); padding: 6px 0 6px 12px; margin: 10px 0; }
.hole-head { display: flex; gap: 12px; align-items: baseline; margin-bottom: 6px; }
.hint { color: var(--muted); font-size: 12px; }
.lookup { display: flex; gap: 8px; margin-bottom: 6px; }
.lookup input { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; width: 240px; }
</style>
