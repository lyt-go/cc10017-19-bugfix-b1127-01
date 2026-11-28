import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import CrossModuleView from '@/views/CrossModuleView.vue'
import OwnershipView from '@/views/OwnershipView.vue'
import SoilSampleDetail from '@/views/SoilSampleDetail.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/cross-module', name: 'cross-module', component: CrossModuleView },
    { path: '/ownership', name: 'ownership', component: OwnershipView },
    { path: '/soil_sample/:id', name: 'soil-sample-detail', component: SoilSampleDetail },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router