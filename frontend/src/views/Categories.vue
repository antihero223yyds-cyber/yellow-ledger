<template>
  <div class="page">
    <div class="page-head">
      <div class="flex">
        <el-button circle size="small" @click="router.push('/ledgers')"><el-icon><ArrowLeft /></el-icon></el-button>
        <div>
          <h2 class="page-title">分类管理</h2>
          <div class="page-sub">{{ detail ? `账本「${detail.name}」· 系统预设分类可停用不可删除，自定义分类被引用后也只能停用` : '加载中…' }}</div>
        </div>
      </div>
      <el-button v-if="canManage" type="primary" @click="openCreate"><el-icon><Plus /></el-icon>新增分类</el-button>
    </div>

    <div v-if="loadError" class="card">
      <el-empty :description="loadError"><el-button type="primary" @click="router.push('/ledgers')">返回账本管理</el-button></el-empty>
    </div>

    <template v-else>
      <div class="card">
        <div class="flex between wrap">
          <el-radio-group v-model="activeType" @change="() => {}">
            <el-radio-button value="expense">支出分类（{{ expenseList.length }}）</el-radio-button>
            <el-radio-button value="income">收入分类（{{ incomeList.length }}）</el-radio-button>
          </el-radio-group>
          <span v-if="!canManage" class="muted small">只有所有者或管理员可以管理分类</span>
        </div>

        <div v-if="!currentList.length" class="empty-tip">暂无分类</div>
        <div v-else class="cat-grid mt-16">
          <div v-for="c in currentList" :key="c.id" class="cat-card" :class="{ inactive: !c.is_active }">
            <div class="flex between">
              <span class="cat-ico" :style="{ background: c.color }">
                <el-icon :size="20" color="#fff"><component :is="resolveIcon(c.icon)" /></el-icon>
              </span>
              <div class="flex" style="gap: 4px">
                <el-tag v-if="c.is_system" size="small" type="info" effect="plain">系统</el-tag>
                <el-tag v-if="!c.is_active" size="small" type="danger" effect="light">已停用</el-tag>
              </div>
            </div>
            <div class="cat-name">{{ c.name }}</div>
            <div class="muted small">{{ c.type === 'expense' ? '支出' : '收入' }} · 排序 {{ c.sort_order }}</div>
            <div v-if="canManage" class="cat-actions">
              <el-switch :model-value="c.is_active" size="small" inline-prompt active-text="启用" inactive-text="停用" @change="(v: any) => toggleActive(c, !!v)" />
              <div class="flex" style="gap: 2px">
                <el-button text type="primary" size="small" @click="openEdit(c)">编辑</el-button>
                <el-button v-if="!c.is_system" text type="danger" size="small" @click="removeCat(c)">删除</el-button>
              </div>
            </div>
          </div>
        </div>
        <div class="muted small mt-16">停用后的分类不会出现在记账和智能记账的可选分类中，但历史账单仍会正常显示原分类；需要恢复时重新启用即可。</div>
      </div>
    </template>

    <!-- 新建 / 编辑弹窗 -->
    <el-dialog v-model="dialogVisible" :title="editing ? '编辑分类' : '新增分类'" width="520px" destroy-on-close>
      <el-form label-position="top">
        <div class="dlg-grid">
          <el-form-item label="分类名称">
            <el-input v-model="form.name" maxlength="20" :disabled="!!(editing && editing.is_system)" placeholder="例如：宠物、旅行" />
            <div v-if="editing && editing.is_system" class="muted small mt-6">系统预设分类不可改名</div>
          </el-form-item>
          <el-form-item label="类型">
            <el-radio-group v-model="form.type" :disabled="!!editing">
              <el-radio-button value="expense">支出</el-radio-button>
              <el-radio-button value="income">收入</el-radio-button>
            </el-radio-group>
          </el-form-item>
        </div>
        <el-form-item label="图标">
          <div class="icon-grid">
            <button
              v-for="ic in CATEGORY_ICONS"
              :key="ic"
              type="button"
              class="icon-item"
              :class="{ active: form.icon === ic }"
              :title="ic"
              @click="form.icon = ic"
            >
              <el-icon :size="18"><component :is="ic" /></el-icon>
            </button>
          </div>
        </el-form-item>
        <el-form-item label="颜色">
          <div class="flex wrap" style="gap: 8px; align-items: center">
            <button
              v-for="col in CATEGORY_COLORS"
              :key="col"
              type="button"
              class="color-item"
              :class="{ active: form.color.toLowerCase() === col.toLowerCase() }"
              :style="{ background: col }"
              @click="form.color = col"
            />
            <el-color-picker v-model="form.color" size="small" />
          </div>
        </el-form-item>
        <div class="dlg-grid">
          <el-form-item label="排序（数字越小越靠前）">
            <el-input-number v-model="form.sort_order" :min="0" :max="9999" class="w-full" />
          </el-form-item>
          <el-form-item v-if="editing" label="状态">
            <el-switch v-model="form.is_active" active-text="启用" inactive-text="停用" />
          </el-form-item>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/http'
import { CATEGORY_COLORS, CATEGORY_ICONS, resolveIcon } from '../utils/icons'
import { showError, showSuccess, showWarn } from '../utils/ui'

const route = useRoute()
const router = useRouter()
const ledgerId = computed(() => Number(route.params.id))

const detail = ref<any>(null)
const categories = ref<any[]>([])
const activeType = ref<'expense' | 'income'>('expense')
const loadError = ref('')

const canManage = computed(() => !!detail.value?.my_permissions?.can_manage_categories)
const expenseList = computed(() => categories.value.filter((c) => c.type === 'expense').sort((a, b) => a.sort_order - b.sort_order || a.id - b.id))
const incomeList = computed(() => categories.value.filter((c) => c.type === 'income').sort((a, b) => a.sort_order - b.sort_order || a.id - b.id))
const currentList = computed(() => (activeType.value === 'expense' ? expenseList.value : incomeList.value))

async function load() {
  loadError.value = ''
  try {
    detail.value = await api.get(`/ledgers/${ledgerId.value}`)
    categories.value = await api.get(`/ledgers/${ledgerId.value}/categories`, { include_inactive: true })
  } catch (e: any) {
    detail.value = null
    loadError.value = e?.message || '账本不存在或无权访问'
  }
}

// ---- 新建 / 编辑 ----
const dialogVisible = ref(false)
const saving = ref(false)
const editing = ref<any>(null)
const form = reactive<any>({ name: '', type: 'expense', icon: 'CollectionTag', color: '#F5C84C', sort_order: 50, is_active: true })

function openCreate() {
  editing.value = null
  Object.assign(form, {
    name: '',
    type: activeType.value,
    icon: 'CollectionTag',
    color: CATEGORY_COLORS[0],
    sort_order: 50,
    is_active: true,
  })
  dialogVisible.value = true
}

function openEdit(c: any) {
  editing.value = c
  Object.assign(form, {
    name: c.name,
    type: c.type,
    icon: resolveIcon(c.icon),
    color: c.color,
    sort_order: c.sort_order,
    is_active: c.is_active,
  })
  dialogVisible.value = true
}

async function submit() {
  if (!form.name.trim()) {
    showWarn('请输入分类名称')
    return
  }
  saving.value = true
  try {
    if (editing.value) {
      const payload: any = {
        icon: form.icon,
        color: form.color,
        sort_order: Number(form.sort_order),
        is_active: !!form.is_active,
      }
      if (!editing.value.is_system) payload.name = form.name.trim()
      await api.put(`/categories/${editing.value.id}`, payload)
      showSuccess('分类已更新')
    } else {
      await api.post(`/ledgers/${ledgerId.value}/categories`, {
        name: form.name.trim(),
        type: form.type,
        icon: form.icon,
        color: form.color,
        sort_order: Number(form.sort_order),
      })
      showSuccess('分类已创建')
    }
    dialogVisible.value = false
    await load()
  } catch (e) {
    showError(e)
  } finally {
    saving.value = false
  }
}

async function toggleActive(c: any, value: boolean) {
  try {
    await api.put(`/categories/${c.id}`, { is_active: value })
    showSuccess(value ? '分类已启用' : '分类已停用')
    await load()
  } catch (e) {
    showError(e)
  }
}

async function removeCat(c: any) {
  try {
    await ElMessageBox.confirm(`确认删除分类「${c.name}」吗？只有未被任何账单/预算引用的自定义分类可以删除。`, '删除分类', {
      type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await api.delete(`/categories/${c.id}`)
    showSuccess('分类已删除')
    await load()
  } catch (e) {
    showError(e)
  }
}

watch(
  () => route.params.id,
  () => {
    if (route.name === 'ledger-categories') load()
  },
)

onMounted(load)
</script>

<style scoped>
.cat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 12px;
}

.cat-card {
  border: 1px solid var(--yl-line);
  border-radius: 14px;
  padding: 12px 14px;
  background: #fffdf8;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cat-card.inactive {
  background: #faf8f3;
  opacity: 0.85;
}

.cat-ico {
  width: 38px;
  height: 38px;
  border-radius: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.cat-name {
  font-weight: 700;
  font-size: 15px;
}

.cat-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1px dashed var(--yl-line);
  padding-top: 8px;
  margin-top: 2px;
}

.icon-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(38px, 1fr));
  gap: 6px;
  width: 100%;
  max-height: 170px;
  overflow-y: auto;
  padding: 4px;
  border: 1px solid var(--yl-line);
  border-radius: 10px;
}

.icon-item {
  width: 36px;
  height: 36px;
  border-radius: 9px;
  border: 1px solid transparent;
  background: #faf6ec;
  color: #6b5f49;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.icon-item.active {
  background: #ffeaa6;
  border-color: #e5b52a;
  color: #5a4200;
}

.color-item {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 2px solid #fff;
  box-shadow: 0 0 0 1px #e5dcc8;
  cursor: pointer;
  padding: 0;
}

.color-item.active {
  box-shadow: 0 0 0 2px #7a5600;
}

.dlg-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}

.w-full {
  width: 100%;
}

.mt-6 {
  margin-top: 6px;
}

@media (max-width: 768px) {
  .cat-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .dlg-grid {
    grid-template-columns: 1fr;
  }
}
</style>
