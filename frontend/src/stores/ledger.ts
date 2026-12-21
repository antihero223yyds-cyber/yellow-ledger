import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/http'

const CURRENT_KEY = 'yl_ledger_id'

export const useLedgerStore = defineStore('ledger', () => {
  const ledgers = ref<any[]>([])
  const currentId = ref<number | null>(Number(localStorage.getItem(CURRENT_KEY)) || null)
  const loaded = ref(false)

  const current = computed(() => ledgers.value.find((l) => l.id === currentId.value) || null)
  const perm = computed<any>(() => current.value?.my_permissions || {})
  const myRole = computed<string>(() => current.value?.my_role || '')
  const isShared = computed(() => current.value?.type === 'shared')

  function select(id: number) {
    currentId.value = id
    localStorage.setItem(CURRENT_KEY, String(id))
  }

  async function loadLedgers() {
    const list = await api.get('/ledgers')
    ledgers.value = list || []
    if (!ledgers.value.some((l) => l.id === currentId.value)) {
      if (ledgers.value.length) select(ledgers.value[0].id)
      else currentId.value = null
    }
    loaded.value = true
    return ledgers.value
  }

  function reset() {
    ledgers.value = []
    loaded.value = false
  }

  return { ledgers, currentId, current, perm, myRole, isShared, loaded, select, loadLedgers, reset }
})
