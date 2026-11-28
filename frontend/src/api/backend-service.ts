import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

export type OwnershipProject = {
  项目编号: string
  项目名称: string
  钻孔: {
    钻孔编号: string
    归属钻孔键: string
    '钻孔深度(m)': string
    status: string
    土样: {
      样品ID: number
      样品编号: string
      归属状态: string
      所属项目: string
      归属钻孔键: string
      可送检: boolean
      回执: { 回执编号: string; 核验状态: string; 是否可办理: boolean } | null
      送检单: { 送检编号: string; 状态: string } | null
    }[]
  }[]
}

export async function loadOwnershipProjects(): Promise<{ projects: OwnershipProject[] }> {
  const response = await request('/api/ownership/projects')
  if (!response.ok) throw new Error('归属工作台读取失败')
  return await response.json()
}

export type UnverifiedSample = {
  样品ID: number
  样品编号: string
  旧孔号: string
  取样钻孔: string
  归属状态: string
  候选工程: string[]
  说明: string
  回执: { 回执编号: string; 核验状态: string } | null
}

export async function loadUnverifiedSamples(): Promise<{ items: UnverifiedSample[]; total: number }> {
  const response = await request('/api/ownership/unverified')
  if (!response.ok) throw new Error('缺证样品读取失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
