<template>
  <div class="chat-page">
    <!-- 顶部标题栏 -->
    <header class="chat-header">
      <button class="menu-btn" @click="showMenu = !showMenu">
        <span class="menu-icon">☰</span>
      </button>
      <div class="header-center">
        <h1 class="title">
          启明
          <span v-if="isTyping" class="typing-indicator">正在输入中...</span>
        </h1>
      </div>
      <div class="header-right">
        <button
          class="safety-help-btn"
          type="button"
          title="安全与帮助"
          aria-label="打开安全与帮助"
          @click="openSafetyHelp"
        >
          <ShieldAlertIcon class="safety-help-icon" :size="20" :stroke-width="2.25" aria-hidden="true" />
        </button>
        <button
          v-if="SHOW_CHECKIN_ENTRY"
          class="checkin-btn"
          :class="{ active: canCheckin }"
          @click="openCheckin"
          title="打卡"
        >✓</button>
        <NoticeInbox
          :notices="inboxNotices"
          :unreadCount="unreadNoticeCount"
          @open="loadInbox"
          @read="handleNoticeRead"
        />
        <button class="settings-btn" @click="$router.push('/settings')">
          <span>⚙</span>
        </button>
      </div>
    </header>

    <!-- 侧边栏菜单 -->
    <div class="sidebar" :class="{ show: showMenu }">
      <div class="sidebar-header">
        <h3>菜单</h3>
        <button @click="showMenu = false" class="close-btn">×</button>
      </div>
      <nav class="sidebar-nav">
        <a href="#" @click.prevent="showAbout">ℹ️ 关于启明</a>
        <a href="#" @click.prevent="goToSettings">⚙️ 个人设置</a>
        <a href="#" @click.prevent="logout">🚪 退出登录</a>
      </nav>
    </div>
    
    <!-- 侧边栏遮罩 -->
    <div v-if="showMenu" class="sidebar-overlay" @click="showMenu = false"></div>

    <!-- 聊天消息区域 -->
    <div class="chat-messages" ref="messagesContainer">
      <div v-if="messages.length === 0" class="empty-state">
        <AiAvatar :size="60" />
        <p class="greeting">{{ currentGreeting }}，{{ user.username }}！</p>
        <p class="intro">我是启明，你有什么想和我聊的吗？</p>
        <p class="safety-note">我是 AI，不能替代专业或紧急帮助。对话用于提供陪伴，并会保存到你的账户中。</p>
      </div>

      <div v-for="(msg, index) in messages" :key="msg.id || index" class="message-group">
        <!-- 时间戳 -->
        <div v-if="shouldShowTimestamp(index)" class="timestamp">
          {{ formatTimestamp(msg.timestamp) }}
        </div>

        <!-- 消息 -->
        <div class="message" :class="msg.role">
          <!-- AI消息：头像在左 -->
          <template v-if="msg.role === 'assistant'">
            <AiAvatar :size="40" />
            <div class="message-body">
              <div v-if="msg.content" class="message-content-wrapper assistant">
                <MessageDecoration type="ai" :size="30" class="bubble-decoration" />
                <div class="message-content assistant">
                  <div v-html="renderMarkdown(msg.content)"></div>
                </div>
                <div v-if="toolStatusLines(msg).length" class="tool-status-stack">
                  <div
                    v-for="(line, statusIndex) in toolStatusLines(msg)"
                    :key="`${msg.id || index}_tool_${statusIndex}`"
                    class="tool-status-line"
                  >
                    {{ line }}
                  </div>
                </div>
              </div>
            </div>
          </template>
          
          <!-- 用户消息：头像在右 -->
          <template v-else>
            <div class="message-body">
              <!-- 纯图片消息 - 无气泡直接展示（只有图片没有文字时显示） -->
              <button
                v-if="msg.image && isValidImage(msg.image)"
                class="image-message"
                type="button"
                title="预览图片"
                @click="previewImage(msg.image)"
              >
                <img :src="msg.image" alt="用户发送的图片" />
              </button>
              <!-- 文字消息 - 不带图片 -->
              <div v-if="msg.content" class="message-content-wrapper user">
                <MessageDecoration type="user" :size="30" class="bubble-decoration" />
                <div class="message-content user">
                  <div v-html="renderMarkdown(msg.content)"></div>
                </div>
              </div>
            </div>
            <UserAvatar :size="40" :avatarUrl="userAvatarUrl" />
          </template>
        </div>
      </div>

      <!-- 加载中指示器 -->
      <div v-if="loading && !isStreaming" class="message assistant">
        <AiAvatar :size="40" />
        <div class="message-content-wrapper assistant">
          <MessageDecoration type="ai" :size="30" class="bubble-decoration" />
          <div class="message-content assistant loading">
            <span class="loading-dot"></span>
            <span class="loading-dot"></span>
            <span class="loading-dot"></span>
          </div>
        </div>
      </div>
    </div>

    <!-- 输入区域 -->
    <div class="chat-input-area">
      <div class="input-divider">
        <svg class="star-deco" width="50" height="50" viewBox="0 0 50 50" xmlns="http://www.w3.org/2000/svg">
          <defs>
            <filter id="starGlow">
              <feGaussianBlur stdDeviation="2" result="coloredBlur"/>
              <feMerge>
                <feMergeNode in="coloredBlur"/>
                <feMergeNode in="SourceGraphic"/>
              </feMerge>
            </filter>
          </defs>
          <g transform="rotate(-20 25 25)">
            <path d="M 25 5 L 28 18 L 42 18 L 31 26 L 34 39 L 25 31 L 16 39 L 19 26 L 8 18 L 22 18 Z" 
                  fill="#FDD152" 
                  stroke="#F4A500" 
                  stroke-width="2"
                  filter="url(#starGlow)"/>
            <circle cx="25" cy="20" r="2" fill="#FFF" opacity="0.8"/>
          </g>
        </svg>
        <div class="divider-line"></div>
      </div>
      <div v-if="pendingImage" class="pending-image" aria-label="待发送图片">
        <button class="pending-image-thumb" type="button" title="预览图片" @click="previewImage(pendingImage)">
          <img :src="pendingImage" alt="待发送图片预览" />
        </button>
        <span>图片已就绪</span>
        <button class="pending-image-remove" type="button" title="移除图片" aria-label="移除图片" @click="removePendingImage">
          <XIcon :size="18" aria-hidden="true" />
        </button>
      </div>
      <div class="input-container">
        <button class="icon-btn attach-btn" @click="triggerImageUpload" title="发送图片">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="3" y="3" width="18" height="18" rx="2" ry="2"/>
            <circle cx="8.5" cy="8.5" r="1.5"/>
            <polyline points="21 15 16 10 5 21"/>
          </svg>
        </button>
        <input
          ref="imageInput"
          type="file"
          accept="image/*"
          @change="handleImageSelect"
          style="display: none"
        />
        <textarea
          v-model="inputMessage"
          @keydown="handleInputKeydown"
          @input="handleTextareaInput"
          @focus="handleInputFocus"
          @blur="handleInputBlur"
          placeholder="输入消息..."
          ref="inputElement"
          class="message-input"
          rows="1"
          name="message"
          enterkeyhint="send"
          autocomplete="off"
          autocorrect="on"
          autocapitalize="sentences"
          spellcheck="true"
          data-form-type="other"
        ></textarea>
        <button class="icon-btn send-btn" @click="sendMessage" :disabled="!canSend">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M22 2L11 13"/>
            <path d="M22 2L15 22L11 13L2 9L22 2Z"/>
          </svg>
        </button>
      </div>
    </div>
    
    <!-- 图片预览 -->
    <Transition name="fade">
      <div v-if="previewImageUrl" class="image-preview-overlay" @click="previewImageUrl = null">
        <img :src="previewImageUrl" @click.stop />
        <button class="close-preview" @click="previewImageUrl = null">×</button>
      </div>
    </Transition>

    <!-- 提示弹窗 -->
    <PromptDialog
      :visible="showPromptDialog"
      :prompt="currentPrompt"
      @submit="handlePromptSubmit"
      @skip="handlePromptSkip"
    />

    <!-- 打卡弹窗 -->
    <CheckinDialog
      v-if="showCheckinDialog"
      :questions="checkinQuestions"
      @close="showCheckinDialog = false"
      @success="handleCheckinSuccess"
    />

    <!-- 通知弹窗 -->
    <NoticePopup
      :visible="!!pendingNotice"
      :notice="pendingNotice"
      @read="handleNoticeDismiss"
    />

    <Transition name="fade">
      <div
        v-if="showSafetyHelp"
        class="safety-help-overlay"
        role="presentation"
        @click.self="showSafetyHelp = false"
      >
        <section
          ref="safetyHelpSheet"
          class="safety-help-sheet"
          role="dialog"
          aria-modal="true"
          aria-labelledby="safety-help-title"
          tabindex="-1"
          @keydown.esc="showSafetyHelp = false"
        >
          <div class="safety-help-header">
            <div>
              <p class="safety-help-kicker">现实支持</p>
              <h2 id="safety-help-title">安全与帮助</h2>
            </div>
            <button class="safety-help-close" type="button" aria-label="关闭" @click="showSafetyHelp = false">
              <XIcon :size="20" aria-hidden="true" />
            </button>
          </div>
          <p class="safety-help-intro">查看这里不会触发报警或自动发送消息。需要时，请优先联系一个能来到你身边的人。</p>
          <button class="safety-action" type="button" @click="copySafetyMessage">
            <Users :size="20" aria-hidden="true" />
            <span><strong>联系身边的人</strong><small>复制一段可以直接发出的求助话</small></span>
          </button>
          <a class="safety-action" href="tel:12356">
            <Phone :size="20" aria-hidden="true" />
            <span><strong>心理援助热线 12356</strong><small>全国统一心理援助热线</small></span>
          </a>
          <div class="emergency-actions">
            <a href="tel:110"><Phone :size="18" aria-hidden="true" /><span>紧急危险 110</span></a>
            <a href="tel:120"><Phone :size="18" aria-hidden="true" /><span>医疗急救 120</span></a>
          </div>
          <p class="safety-help-boundary">启明可以陪你把下一步说清楚，但不能替代现实中的紧急帮助。</p>
        </section>
      </div>
    </Transition>

  </div>
</template>

<script setup>
import { ref, onMounted, nextTick, computed, onUnmounted, onActivated, onDeactivated } from 'vue'
import { useRouter } from 'vue-router'
import { chatAPI, userAPI, promptAPI, checkinAPI, noticeAPI, statusAPI } from '../api'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { toast, confirm } from '../utils/toast'
import AiAvatar from '../components/AiAvatar.vue'
import UserAvatar from '../components/UserAvatar.vue'
import MessageDecoration from '../components/MessageDecoration.vue'
import PromptDialog from '../components/PromptDialog.vue'
import CheckinDialog from '../components/CheckinDialog.vue'
import NoticePopup from '../components/NoticePopup.vue'
import NoticeInbox from '../components/NoticeInbox.vue'
import { Phone, ShieldAlert as ShieldAlertIcon, Users, X as XIcon } from 'lucide-vue-next'
import { resolveStaticUrl } from '../utils/url'
import { formatShanghaiChatTimestamp, getShanghaiHour, getShanghaiIsoTimestamp } from '../utils/datetime'

defineOptions({ name: 'Chat' })

const NOTICE_SYNC_KEY = 'smile-chat-notice-read-sync'
const SHOW_CHECKIN_ENTRY = false
const MAX_SOURCE_IMAGE_BYTES = 10 * 1024 * 1024
const MAX_IMAGE_BYTES = 2_500_000
const MAX_IMAGE_DIMENSION = 1600

const router = useRouter()
const user = ref(JSON.parse(localStorage.getItem('user') || '{}'))

// 消息列表
const messages = ref([])
const inputMessage = ref('')
const loading = ref(false)
const isTyping = ref(false)
const isStreaming = ref(false)
const showMenu = ref(false)
const showSafetyHelp = ref(false)
const safetyHelpSheet = ref(null)
const messagesContainer = ref(null)
const inputElement = ref(null)
const imageInput = ref(null)
const previewImageUrl = ref(null)
const pendingImage = ref(null)
const textareaMaxHeight = 120
let viewportResizeRaf = null

// 请求控制
let currentAbortController = null
let hasPendingAfterStream = false

// 用户头像URL（全页面共享，避免重复请求）
const userAvatarUrl = ref('')

// 提示系统状态
const showPromptDialog = ref(false)
const currentPrompt = ref(null)
const promptQueue = ref([])
const promptServerMsgCount = ref(0)

// 打卡系统状态
const canCheckin = ref(false)
const checkinQuestions = ref([])
const showCheckinDialog = ref(false)

// 通知系统状态
const pendingNotice = ref(null)
const pendingNoticeQueue = ref([])
const inboxNotices = ref([])
const unreadNoticeCount = computed(() =>
  inboxNotices.value.filter(n => !n.read_at).length
)
let globalListenersAttached = false
let viewportListenersAttached = false
let checkinSyncTimer = null
let checkinSyncInFlight = false
const CHECKIN_STATUS_SYNC_INTERVAL_MS = 60000
const toolStatusTick = ref(0)
let toolStatusTimer = null
let toolStatusPollTimer = null
let toolStatusPollInFlight = false

const isPageVisible = () => {
  if (typeof document === 'undefined') return true
  return document.visibilityState === 'visible' && !document.hidden
}

const removeNoticeFromLocalState = (noticeId) => {
  pendingNoticeQueue.value = pendingNoticeQueue.value.filter(n => n.id !== noticeId)
  inboxNotices.value = inboxNotices.value.map(n =>
    n.id === noticeId ? { ...n, read_at: n.read_at || getShanghaiIsoTimestamp() } : n
  )
  if (pendingNotice.value?.id === noticeId) {
    pendingNotice.value = null
    setTimeout(() => showNextNotice(), 0)
  }
}

const broadcastNoticeRead = (noticeId) => {
  try {
    localStorage.setItem(NOTICE_SYNC_KEY, JSON.stringify({
      id: noticeId,
      at: Date.now(),
    }))
  } catch {}
}

const mergePendingNotices = (notices) => {
  const existingIds = new Set([
    ...pendingNoticeQueue.value.map(n => n.id),
    ...(pendingNotice.value ? [pendingNotice.value.id] : []),
  ])
  const fresh = (notices || []).filter(n => n?.id && !existingIds.has(n.id))
  if (fresh.length > 0) {
    pendingNoticeQueue.value.push(...fresh)
  }
}

// 计算是否可以发送（loading时也可以发，用于中断当前请求）
const canSend = computed(() => {
  return inputMessage.value.trim().length > 0 || Boolean(pendingImage.value)
})

// 根据时间显示问候语
const currentGreeting = computed(() => {
  const hour = getShanghaiHour()
  if (hour < 6) return '夜深了'
  if (hour < 9) return '早上好'
  if (hour < 12) return '上午好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

// 生成消息ID
const generateId = () => Date.now().toString(36) + Math.random().toString(36).substr(2)

const normalizeSegment = (content) => {
  if (!content) return ''
  return String(content).replace(/。\s*$/, '')
}

const toolStatusLines = (msg) => {
  const statuses = msg?.toolStatuses || []
  const lines = statuses.flatMap(status => [status?.ui_status, status?.reason])
    .map(value => String(value ?? '').trim())
    .filter(Boolean)
  const uniqueLines = Array.from(new Set(lines))
  if (uniqueLines.length > 0) {
    return uniqueLines
  }
  return msg?.uiStatus ? [msg.uiStatus] : []
}

const collectToolStatusRefs = () => {
  const jobIds = new Set()
  const patchIds = new Set()
  messages.value.forEach(msg => {
    ;(msg.toolStatuses || []).forEach(status => {
      const result = status?.result || {}
      if (result.job_id) jobIds.add(result.job_id)
      if (result.patch_id) patchIds.add(result.patch_id)
    })
  })
  return {
    jobIds: Array.from(jobIds),
    patchIds: Array.from(patchIds),
  }
}

const patchToToolStatus = (patch) => ({
  tool_name: 'prompt.patch_request',
  status: patch.status || 'queued',
  ui_status: patch.ui_status || '',
  reason: patch.reason || patch.patch_summary || '',
  skip_reason: patch.skip_reason || '',
  error: patch.error || '',
  result: {
    ...(patch.result || {}),
    patch_id: patch.patch_id,
  },
})

const jobToToolStatus = (job) => ({
  tool_name: job.tool_name || '',
  status: job.status || 'queued',
  ui_status: job.ui_status || '',
  reason: job.reason || '',
  error: job.error || '',
  result: {
    ...(job.result || {}),
    job_id: job.job_id,
  },
})

const mergeRealtimeToolStatuses = (payload) => {
  const patchMap = new Map((payload?.prompt_patches || []).map(item => [item.patch_id, patchToToolStatus(item)]))
  const jobMap = new Map((payload?.tool_jobs || []).map(item => [item.job_id, jobToToolStatus(item)]))
  let changed = false

  messages.value = messages.value.map(msg => {
    if (!Array.isArray(msg.toolStatuses) || msg.toolStatuses.length === 0) return msg
    const nextStatuses = msg.toolStatuses.map(status => {
      const result = status?.result || {}
      const next = result.patch_id ? patchMap.get(result.patch_id) : result.job_id ? jobMap.get(result.job_id) : null
      if (!next) return status
      if (JSON.stringify(next) !== JSON.stringify(status)) changed = true
      return { ...status, ...next, result: { ...(status.result || {}), ...(next.result || {}) } }
    })
    return changed ? { ...msg, toolStatuses: nextStatuses } : msg
  })
}

const pollToolStatuses = async () => {
  if (toolStatusPollInFlight) return
  const refs = collectToolStatusRefs()
  if (refs.jobIds.length === 0 && refs.patchIds.length === 0) return
  toolStatusPollInFlight = true
  try {
    const payload = await statusAPI.getToolStatus(refs)
    mergeRealtimeToolStatuses(payload)
  } catch (err) {
    console.warn('工具状态同步失败:', err)
  } finally {
    toolStatusPollInFlight = false
  }
}

const expandHistoryMessage = (msg) => {
  const base = {
    role: msg.role,
    image: normalizeImageDataUrl(msg.image || null),
    timestamp: new Date(msg.timestamp)
  }

  if (msg.role !== 'assistant') {
    return [{
      ...base,
      id: msg.id || generateId(),
      content: msg.content,
    }]
  }

  const segments = Array.isArray(msg.segments) && msg.segments.length > 0
    ? msg.segments
    : [msg.content]

  const normalizedSegments = segments
    .map(segment => normalizeSegment(segment))
    .filter(Boolean)

  return normalizedSegments.map((segment, index) => ({
    ...base,
    id: `${msg.id || generateId()}_seg_${index}`,
    content: segment,
    uiStatus: index === normalizedSegments.length - 1 ? (msg.ui_status || '') : '',
    toolStatuses: index === normalizedSegments.length - 1 ? (msg.tool_statuses || []) : [],
    stateUpdate: msg.state_update || {},
  }))
}

const normalizeImageMime = (mime) => {
  const value = String(mime || '').trim().toLowerCase()
  if (value === 'image/jpg') return 'image/jpeg'
  return value
}

const inferImageMimeFromBytes = (bytes) => {
  if (!bytes || bytes.length === 0) return ''
  if (
    bytes.length >= 8 &&
    bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47 &&
    bytes[4] === 0x0d && bytes[5] === 0x0a && bytes[6] === 0x1a && bytes[7] === 0x0a
  ) {
    return 'image/png'
  }
  if (bytes.length >= 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) {
    return 'image/jpeg'
  }
  if (
    bytes.length >= 6 &&
    bytes[0] === 0x47 && bytes[1] === 0x49 && bytes[2] === 0x46 &&
    bytes[3] === 0x38 && (bytes[4] === 0x37 || bytes[4] === 0x39) && bytes[5] === 0x61
  ) {
    return 'image/gif'
  }
  if (bytes.length >= 2 && bytes[0] === 0x42 && bytes[1] === 0x4d) {
    return 'image/bmp'
  }
  if (
    bytes.length >= 12 &&
    bytes[0] === 0x52 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x46 &&
    bytes[8] === 0x57 && bytes[9] === 0x45 && bytes[10] === 0x42 && bytes[11] === 0x50
  ) {
    return 'image/webp'
  }
  return ''
}

const normalizeImageDataUrl = (image) => {
  if (!image || typeof image !== 'string' || !image.startsWith('data:')) return image
  const commaIndex = image.indexOf(',')
  if (commaIndex < 0) return image
  const header = image.slice(5, commaIndex)
  const base64 = image.slice(commaIndex + 1)
  const mime = normalizeImageMime(header.split(';', 1)[0])
  if (mime && mime !== 'application/octet-stream' && mime.startsWith('image/')) {
    return image
  }

  try {
    const binary = atob(base64.slice(0, 128))
    const bytes = new Uint8Array(binary.length)
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i)
    }
    const inferredMime = inferImageMimeFromBytes(bytes)
    if (inferredMime) {
      return `data:${inferredMime};base64,${base64}`
    }
  } catch {
    return image
  }

  return image
}

const blobToDataUrl = (blob) => new Promise((resolve, reject) => {
  const reader = new FileReader()
  reader.onload = () => resolve(String(reader.result || ''))
  reader.onerror = () => reject(reader.error || new Error('图片读取失败'))
  reader.readAsDataURL(blob)
})

const loadLocalImage = (file) => new Promise((resolve, reject) => {
  const objectUrl = URL.createObjectURL(file)
  const image = new Image()
  image.onload = () => {
    URL.revokeObjectURL(objectUrl)
    resolve(image)
  }
  image.onerror = () => {
    URL.revokeObjectURL(objectUrl)
    reject(new Error('浏览器无法解码这张图片'))
  }
  image.src = objectUrl
})

const canvasToBlob = (canvas, type, quality) => new Promise((resolve, reject) => {
  canvas.toBlob(blob => {
    if (blob) resolve(blob)
    else reject(new Error('图片压缩失败'))
  }, type, quality)
})

const buildImageDataUrl = async (file) => {
  const image = await loadLocalImage(file)
  const scale = Math.min(1, MAX_IMAGE_DIMENSION / Math.max(image.naturalWidth, image.naturalHeight))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))
  const context = canvas.getContext('2d', { alpha: true })
  if (!context) throw new Error('浏览器无法处理这张图片')
  context.drawImage(image, 0, 0, canvas.width, canvas.height)

  let blob = null
  for (const quality of [0.86, 0.72, 0.58]) {
    blob = await canvasToBlob(canvas, 'image/webp', quality)
    if (blob.size <= MAX_IMAGE_BYTES) break
  }
  if (!blob || blob.size > MAX_IMAGE_BYTES) {
    throw new Error('图片压缩后仍然过大，请换一张尺寸更小的图片')
  }
  return blobToDataUrl(blob)
}

// 加载聊天历史
const loadHistory = async () => {
  try {
    const response = await chatAPI.getHistory(100)
    const history = Array.isArray(response.history) ? response.history : []
    messages.value = history.flatMap(msg => expandHistoryMessage(msg))
    scrollToBottom()
  } catch (err) {
    console.error('加载历史失败:', err)
  }
}

// 发送消息（核心逻辑）
const sendMessage = async () => {
  const textContent = inputMessage.value.trim()
  const imageBase64 = pendingImage.value
  
  // 如果没有内容和图片，直接返回
  if (!textContent && !imageBase64) return
  
  // 清空输入
  inputMessage.value = ''
  pendingImage.value = null
  nextTick(() => resetTextareaHeight())
  
  // 添加用户消息（无论什么状态都先添加）
  const userMsg = {
    id: generateId(),
    role: 'user',
    content: textContent || '',
    image: imageBase64 || null,
    timestamp: new Date()
  }
  messages.value.push(userMsg)
  scrollToBottom()
  // 用户发送后立即从后端同步一次打卡状态，避免前端高亮滞后
  setTimeout(() => refreshCheckinStatus(), 120)
  
  // 情况1：AI正在等待回复（loading但还没开始流式输出）
  // → 立即中断当前请求，重新发送包含新消息的请求
  if (loading.value && !isStreaming.value) {
    console.log('AI等待中，中断并重新发送')
    // 取消当前请求
    if (currentAbortController) {
      currentAbortController.abort()
      currentAbortController = null
    }
    loading.value = false
    isTyping.value = false
    // 重新发送请求（包含刚添加的新消息）
    await requestAIResponse()
    return
  }
  
  // 情况2：AI正在流式输出
  // → 顺序处理，等AI输出完再发送
  if (isStreaming.value) {
    hasPendingAfterStream = true
    toast.info('消息已排队，等待当前回复完成')
    return
  }
  
  // 情况3：空闲状态，直接发送
  await requestAIResponse()
}

// 请求AI回复
const requestAIResponse = async () => {
  loading.value = true
  isTyping.value = true
  
  // 创建新的AbortController
  currentAbortController = new AbortController()
  
  try {
    // 收集最近的消息（包含图片）
    const recentMessages = collectRecentMessages()
    
    const response = await chatAPI.sendMessageWithContext(recentMessages, {
      signal: currentAbortController.signal
    })
    
    // 开始流式渲染
    isStreaming.value = true
    loading.value = false
    isTyping.value = false
    
    // 检查是否有 segments（多条消息分开显示）
    const segments = response.segments && response.segments.length > 0
      ? response.segments
      : [response.reply || response.content || '']
    
    // 逐条显示每个 segment
    for (let i = 0; i < segments.length; i++) {
      let segmentContent = segments[i]
      if (!segmentContent) continue
      segmentContent = normalizeSegment(segmentContent)
      
      // 添加AI回复消息
      const aiMsg = {
        id: generateId(),
        role: 'assistant',
        content: '',
        timestamp: new Date(),
        uiStatus: i === segments.length - 1 ? (response.ui_status || '') : '',
        toolStatuses: i === segments.length - 1 ? (response.tool_statuses || []) : [],
        stateUpdate: response.state_update || {},
      }
      messages.value.push(aiMsg)
      const msgIndex = messages.value.length - 1
      
      // 流式渲染当前 segment
      await streamRenderMessage(segmentContent, msgIndex)
      
      // 如果还有下一条，稍作停顿（模拟多条消息发送）
      if (i < segments.length - 1) {
        await new Promise(resolve => setTimeout(resolve, 400))
      }
    }
    
    isStreaming.value = false
    
    // AI回复完成后，评估是否需要展示提示，并刷新打卡状态
    setTimeout(() => pollToolStatuses(), 300)
    setTimeout(() => evaluatePrompts(), 500)
    setTimeout(() => refreshCheckinStatus(), 600)
    
    // 如果期间有新的用户消息，按顺序在当前回复完成后再请求AI
    if (hasPendingAfterStream) {
      hasPendingAfterStream = false
      await requestAIResponse()
    }
    
  } catch (err) {
    const status = err?.response?.status
    const isCanceled = err?.code === 'ERR_CANCELED' || err?.name === 'AbortError'
    const isTimeout = err?.code === 'ECONNABORTED' || /timeout/i.test(err?.message || '')
    const isNetworkError = !status && (err?.code === 'ERR_NETWORK' || /network error/i.test(err?.message || ''))
    if (isCanceled || status === 499) {
      console.log('请求已取消/被新消息中断')
    } else if (isTimeout || isNetworkError) {
      const reason = isTimeout ? '超时' : '网络异常'
      console.error(`请求${reason}:`, err)
      appendSafeFallback(`等待回复${reason}`)
      try {
        await loadHistory()
      } catch (refreshErr) {
        console.error(`${reason}后刷新历史失败:`, refreshErr)
      }
    } else {
      console.error('发送消息失败:', err)
      appendSafeFallback('消息发送失败')
    }
    loading.value = false
    isTyping.value = false
    isStreaming.value = false
  }
  
  currentAbortController = null
}

const crisisHelpText = [
  '如果你现在可能伤害自己或别人，请先去有人的地方，并联系一个能到你身边的人。',
  '眼前有危险时请立即拨打 110 或 120；也可以拨打全国统一心理援助热线 12356。',
  '启明可以继续陪你说清下一步，但不能替代现实中的紧急帮助。',
].join('\n\n')

const openSafetyHelp = async () => {
  showSafetyHelp.value = true
  await nextTick()
  safetyHelpSheet.value?.focus()
}

const pushLocalAssistantMessage = (content) => {
  messages.value.push({
    id: generateId(),
    role: 'assistant',
    content,
    timestamp: new Date(),
    uiStatus: '',
    toolStatuses: [],
    stateUpdate: { safety_level: 'red', risk_flags: ['local_safety_fallback'] },
  })
  scrollToBottom()
}

const copySafetyMessage = async () => {
  const text = '我现在状态不太好，能不能来陪我一下，或者先给我打个电话？'
  try {
    await navigator.clipboard.writeText(text)
    toast.success('求助消息已复制')
  } catch {
    inputMessage.value = text
    toast.info('已放入输入框，你也可以发给身边的人')
  }
}

const appendSafeFallback = (reason) => {
  pushLocalAssistantMessage(`${reason}，启明暂时无法连接服务器。\n\n${crisisHelpText}`)
}

// 仅发送最后一条用户消息，Context 由服务端基于持久化历史统一组装
const collectRecentMessages = () => {
  for (let i = messages.value.length - 1; i >= 0; i--) {
    const msg = messages.value[i]
    if (msg.role !== 'user') continue

    const result = [{
      role: 'user',
      content: msg.content || ''
    }]

    if (msg.image && typeof msg.image === 'string') {
      result[0].image = normalizeImageDataUrl(msg.image) || msg.image
    }

    return result
  }

  return []
}

// 流式渲染消息
const streamRenderMessage = async (fullContent, messageIndex) => {
  if (!fullContent) return
  
  let displayed = ''
  
  for (let i = 0; i < fullContent.length; i++) {
    displayed += fullContent[i]
    messages.value[messageIndex].content = displayed
    
    const char = fullContent[i]
    const isChineseChar = /[\u4e00-\u9fff]/.test(char)
    await new Promise(resolve => setTimeout(resolve, isChineseChar ? 25 : 12))
    
    if (i % 15 === 0) scrollToBottom()
  }
  
  messages.value[messageIndex].content = fullContent
  scrollToBottom()
}

// 触发图片选择
const triggerImageUpload = () => {
  imageInput.value?.click()
}

// 处理图片选择
const handleImageSelect = async (event) => {
  const file = event.target.files[0]
  if (!file) return
  
  // 检查文件大小
  if (file.size > MAX_SOURCE_IMAGE_BYTES) {
    toast.error('图片大小不能超过10MB')
    event.target.value = ''
    return
  }
  
  try {
    const base64 = await buildImageDataUrl(file)
    pendingImage.value = base64
    nextTick(() => inputElement.value?.focus())
  } catch (err) {
    console.error('图片读取失败:', err)
    toast.error('图片读取失败，请重试')
  }
  
  // 清空input
  event.target.value = ''
}

const removePendingImage = () => {
  pendingImage.value = null
  if (imageInput.value) imageInput.value.value = ''
}

// 预览图片
const previewImage = (url) => {
  previewImageUrl.value = url
}

// 检查是否是有效的图片（base64或URL）
const isValidImage = (img) => {
  if (!img || typeof img !== 'string') return false
  return img.startsWith('data:image') || img.startsWith('http')
}

// 渲染Markdown (with XSS sanitization)
const renderMarkdown = (content) => {
  if (!content) return ''
  try {
    const html = marked(content, { breaks: true })
    return DOMPurify.sanitize(html)
  } catch {
    return DOMPurify.sanitize(String(content))
  }
}

// 判断是否显示时间戳
const shouldShowTimestamp = (index) => {
  if (index === 0) return true
  const current = new Date(messages.value[index].timestamp)
  const previous = new Date(messages.value[index - 1].timestamp)
  return (current - previous) > 5 * 60 * 1000
}

// 格式化时间戳
const formatTimestamp = (timestamp) => {
  return formatShanghaiChatTimestamp(timestamp)
}

// 滚动到底部
const scrollToBottom = () => {
  nextTick(() => {
    if (messagesContainer.value) {
      messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight
    }
  })
}

const resetTextareaHeight = () => {
  const el = inputElement.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, textareaMaxHeight)}px`
  el.style.overflowY = el.scrollHeight > textareaMaxHeight ? 'auto' : 'hidden'
}

const handleTextareaInput = () => {
  resetTextareaHeight()
}

const handleInputKeydown = (event) => {
  if (event.key !== 'Enter') return

  const isDesktopLike = typeof window !== 'undefined' && window.matchMedia('(min-width: 769px)').matches

  if (event.shiftKey) {
    if (isDesktopLike) {
      return
    }
    event.preventDefault()
    return
  }

  if (event.nativeEvent?.isComposing || event.isComposing) return

  event.preventDefault()
  sendMessage()
}

const handleInputFocus = () => {
  updateViewportMetrics()
  resetWindowScroll()
  ;[80, 180, 320].forEach((delay) => {
    window.setTimeout(() => {
      updateViewportMetrics()
      resetWindowScroll()
      scrollToBottom()
    }, delay)
  })
}

const handleInputBlur = () => {
  window.setTimeout(() => {
    updateViewportMetrics()
    resetWindowScroll()
  }, 180)
}

const resetWindowScroll = () => {
  if (typeof window === 'undefined' || typeof document === 'undefined') return
  const scrollingElement = document.scrollingElement
  if (scrollingElement && scrollingElement.scrollTop !== 0) {
    scrollingElement.scrollTop = 0
  }
  if (window.scrollY !== 0 || window.scrollX !== 0) {
    window.scrollTo(0, 0)
  }
}

// 同步移动端可视区尺寸和偏移，降低 iOS 软键盘导致的错位
const updateViewportMetrics = () => {
  if (typeof window === 'undefined' || typeof document === 'undefined') return

  const viewport = window.visualViewport
  const viewportHeight = viewport?.height || window.innerHeight
  const viewportOffsetTop = Math.max(0, viewport?.offsetTop || 0)
  const layoutViewportHeight = window.innerHeight || viewportHeight
  const keyboardInset = Math.max(0, layoutViewportHeight - viewportHeight - viewportOffsetTop)

  document.documentElement.style.setProperty('--app-height', `${Math.round(viewportHeight)}px`)
  document.documentElement.style.setProperty('--viewport-offset-top', `${Math.round(viewportOffsetTop)}px`)
  document.documentElement.style.setProperty('--keyboard-inset-height', `${Math.round(keyboardInset)}px`)

  if (keyboardInset > 0 || document.activeElement === inputElement.value) {
    resetWindowScroll()
  }
}

const handleViewportChange = () => {
  if (viewportResizeRaf) {
    cancelAnimationFrame(viewportResizeRaf)
  }
  viewportResizeRaf = requestAnimationFrame(() => {
    updateViewportMetrics()
    if (typeof document !== 'undefined' && document.activeElement === inputElement.value) {
      scrollToBottom()
    }
    viewportResizeRaf = null
  })
}

const attachViewportListeners = () => {
  if (viewportListenersAttached || typeof window === 'undefined') return
  window.addEventListener('resize', handleViewportChange)
  window.visualViewport?.addEventListener('resize', handleViewportChange)
  window.visualViewport?.addEventListener('scroll', handleViewportChange)
  viewportListenersAttached = true
}

const detachViewportListeners = () => {
  if (!viewportListenersAttached || typeof window === 'undefined') return
  window.removeEventListener('resize', handleViewportChange)
  window.visualViewport?.removeEventListener('resize', handleViewportChange)
  window.visualViewport?.removeEventListener('scroll', handleViewportChange)
  if (viewportResizeRaf) {
    cancelAnimationFrame(viewportResizeRaf)
    viewportResizeRaf = null
  }
  if (typeof document !== 'undefined') {
    document.documentElement.style.setProperty('--viewport-offset-top', '0px')
    document.documentElement.style.setProperty('--keyboard-inset-height', '0px')
  }
  viewportListenersAttached = false
}

// 显示关于
const showAbout = () => {
  showMenu.value = false
  toast.info('启明 - 你的AI伙伴 v1.0')
}

// 跳转设置
const goToSettings = () => {
  showMenu.value = false
  router.push('/settings')
}

// 退出登录
const logout = async () => {
  showMenu.value = false
  const confirmed = await confirm({
    title: '退出登录',
    message: '确定要退出登录吗？',
    type: 'danger',
    confirmText: '退出'
  })
  
  if (confirmed) {
    if (currentAbortController) {
      currentAbortController.abort()
      currentAbortController = null
    }
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    router.replace('/login')
  }
}

// 同步用户头像（只请求一次，更新响应式变量）
const syncUserAvatar = async () => {
  // 先从localStorage读取，立即显示
  try {
    const storedUser = JSON.parse(localStorage.getItem('user') || '{}')
    if (storedUser.avatar) {
      userAvatarUrl.value = resolveStaticUrl(storedUser.avatar)
    }
  } catch {}
  
  // 然后请求profile更新（如果有变化）
  try {
    const profile = await userAPI.getProfile()
    if (profile && profile.avatar) {
      userAvatarUrl.value = resolveStaticUrl(profile.avatar)
      
      // 同步到localStorage
      const storedUser = JSON.parse(localStorage.getItem('user') || '{}')
      if (storedUser.avatar !== profile.avatar) {
        storedUser.avatar = profile.avatar
        localStorage.setItem('user', JSON.stringify(storedUser))
      }
    }
  } catch {
    // 静默失败，使用localStorage中的缓存
  }
}

// ==================== 提示系统逻辑 ====================
const evaluatePrompts = async () => {
  try {
    const response = await promptAPI.evaluate(0)
    promptServerMsgCount.value = Number(response.server_msg_count || 0)
    const prompts = response.prompts_to_show || []
    
    if (prompts.length > 0) {
      // 加入队列
      promptQueue.value = prompts
      showNextPrompt()
    }
  } catch (err) {
    console.error('评估提示失败:', err)
  }
}

const showNextPrompt = () => {
  if (promptQueue.value.length === 0) {
    showPromptDialog.value = false
    currentPrompt.value = null
    return
  }
  
  currentPrompt.value = promptQueue.value.shift()
  showPromptDialog.value = true
  
  // 记录展示
  const clientRequestId = generateId()
  currentPrompt.value._clientRequestId = clientRequestId
  promptAPI.recordShown(
    currentPrompt.value.prompt_group_id,
    clientRequestId,
    promptServerMsgCount.value
  ).catch(err => console.error('记录展示失败:', err))
}

const handlePromptSubmit = async (answer) => {
  if (!currentPrompt.value) return
  
  const groupId = currentPrompt.value.prompt_group_id
  const clientRequestId = generateId()
  
  try {
    await promptAPI.submitAnswer(groupId, clientRequestId, answer, promptServerMsgCount.value)
  } catch (err) {
    console.error('提交回答失败:', err)
  }
  
  showPromptDialog.value = false
  currentPrompt.value = null
  
  // 展示下一个提示（如果有）
  setTimeout(() => showNextPrompt(), 300)
}

const handlePromptSkip = async () => {
  if (!currentPrompt.value) return
  
  const groupId = currentPrompt.value.prompt_group_id
  const clientRequestId = generateId()
  
  try {
    await promptAPI.skip(groupId, clientRequestId, promptServerMsgCount.value)
  } catch (err) {
    console.error('跳过提示失败:', err)
  }
  
  showPromptDialog.value = false
  currentPrompt.value = null
  
  // 展示下一个提示（如果有）
  setTimeout(() => showNextPrompt(), 300)
}

// ==================== 打卡系统逻辑 ====================
const refreshCheckinStatus = async () => {
  if (checkinSyncInFlight) return
  checkinSyncInFlight = true
  try {
    const res = await checkinAPI.getStatus()
    canCheckin.value = res.can_checkin
    checkinQuestions.value = res.questions || []
  } catch (e) {
    console.error('获取打卡状态失败', e)
  } finally {
    checkinSyncInFlight = false
  }
}

const startCheckinAutoSync = () => {
  stopCheckinAutoSync()
  checkinSyncTimer = window.setInterval(() => {
    if (!isPageVisible()) return
    refreshCheckinStatus()
  }, CHECKIN_STATUS_SYNC_INTERVAL_MS)
}

const stopCheckinAutoSync = () => {
  if (checkinSyncTimer) {
    clearInterval(checkinSyncTimer)
    checkinSyncTimer = null
  }
}

const openCheckin = async () => {
  await refreshCheckinStatus()
  if (!canCheckin.value) {
    toast.info('还不能打卡，继续聊天吧～')
    return
  }
  if (!checkinQuestions.value.length) {
    toast.error('打卡题目加载失败，请稍后重试')
    return
  }
  showCheckinDialog.value = true
}

const handleCheckinSuccess = async () => {
  showCheckinDialog.value = false
  toast.success('打卡成功！')
  await Promise.all([refreshCheckinStatus(), loadPendingNotices(), loadInbox()])
}

// ==================== 通知系统逻辑 ====================
const loadPendingNotices = async () => {
  try {
    const res = await noticeAPI.getPending()
    const notices = res.notices || []
    if (notices.length > 0) {
      mergePendingNotices(notices)
      showNextNotice()
    }
  } catch (e) {
    console.error('获取通知失败', e)
  }
}

const loadInbox = async () => {
  try {
    const res = await noticeAPI.getInbox()
    inboxNotices.value = res.notices || []
  } catch (e) {
    console.error('获取收件箱失败', e)
  }
}

const showNextNotice = () => {
  if (!isPageVisible()) return
  if (pendingNoticeQueue.value.length === 0) {
    pendingNotice.value = null
    return
  }
  pendingNotice.value = pendingNoticeQueue.value.shift()
  noticeAPI.markShown(pendingNotice.value.id).catch(() => {})
}

const handleNoticeDismiss = async (noticeId) => {
  await noticeAPI.markRead(noticeId).catch(() => {})
  broadcastNoticeRead(noticeId)
  removeNoticeFromLocalState(noticeId)
  setTimeout(() => showNextNotice(), 300)
}

const handleNoticeRead = async (noticeId) => {
  await noticeAPI.markRead(noticeId).catch(() => {})
  broadcastNoticeRead(noticeId)
  removeNoticeFromLocalState(noticeId)
  await loadInbox()
}

const checkWeekendSurvey = async () => {
  try {
    const res = await checkinAPI.checkWeekendSurvey()
    if (res.should_popup && res.notice_id) {
      const surveyNotice = {
        id: res.notice_id,
        title: '本周问卷提醒',
        content: res.notice_content || '请填写本周问卷',
        created_at: getShanghaiIsoTimestamp(),
      }
      mergePendingNotices([surveyNotice])
      if (!pendingNotice.value) showNextNotice()
      // 刷新收件箱，让问卷通知出现在邮件图标里
      loadInbox()
    }
  } catch (e) {
    console.error('周问卷检查失败', e)
  }
}

const handleVisibilityChange = async () => {
  if (!isPageVisible()) return
  await Promise.all([refreshCheckinStatus(), loadPendingNotices(), loadInbox()])
  await checkWeekendSurvey()
  if (!pendingNotice.value) {
    showNextNotice()
  }
}

const handleStorageSync = (event) => {
  if (event.key !== NOTICE_SYNC_KEY || !event.newValue) return
  try {
    const payload = JSON.parse(event.newValue)
    if (payload?.id) {
      removeNoticeFromLocalState(payload.id)
    }
  } catch {}
}

const attachGlobalListeners = () => {
  if (globalListenersAttached) return
  document.addEventListener('visibilitychange', handleVisibilityChange)
  window.addEventListener('storage', handleStorageSync)
  globalListenersAttached = true
}

const detachGlobalListeners = () => {
  if (!globalListenersAttached) return
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  window.removeEventListener('storage', handleStorageSync)
  globalListenersAttached = false
}

const startToolStatusTicker = () => {
  if (toolStatusTimer) return
  toolStatusTimer = window.setInterval(() => {
    toolStatusTick.value += 1
  }, 2600)
}

const stopToolStatusTicker = () => {
  if (!toolStatusTimer) return
  window.clearInterval(toolStatusTimer)
  toolStatusTimer = null
}

const startToolStatusPolling = () => {
  if (toolStatusPollTimer) return
  toolStatusPollTimer = window.setInterval(() => {
    if (!isPageVisible()) return
    pollToolStatuses()
  }, 3200)
  pollToolStatuses()
}

const stopToolStatusPolling = () => {
  if (!toolStatusPollTimer) return
  window.clearInterval(toolStatusPollTimer)
  toolStatusPollTimer = null
}

onMounted(async () => {
  updateViewportMetrics()
  attachViewportListeners()
  nextTick(() => resetTextareaHeight())
  startToolStatusPolling()

  // 并行加载历史和同步头像
  await Promise.all([loadHistory(), syncUserAvatar()])
  // 初始化打卡状态和通知
  await Promise.all([refreshCheckinStatus(), loadPendingNotices(), loadInbox()])
  // 周末问卷检查
  checkWeekendSurvey()
  attachGlobalListeners()
  startCheckinAutoSync()
})

onActivated(() => {
  updateViewportMetrics()
  attachViewportListeners()
  attachGlobalListeners()
  startCheckinAutoSync()
  startToolStatusPolling()
  nextTick(() => resetTextareaHeight())
  scrollToBottom()
  if (isPageVisible()) {
    handleVisibilityChange()
  }
})

onDeactivated(() => {
  detachViewportListeners()
  detachGlobalListeners()
  stopCheckinAutoSync()
  stopToolStatusPolling()
})

onUnmounted(() => {
  // 清理AbortController
  if (currentAbortController) {
    currentAbortController.abort()
  }
  detachViewportListeners()
  detachGlobalListeners()
  stopCheckinAutoSync()
  stopToolStatusPolling()
})
</script>

<style scoped>
.chat-page {
  display: flex;
  flex-direction: column;
  position: fixed;
  top: var(--viewport-offset-top);
  left: 50%;
  transform: translateX(-50%);
  height: 100vh;
  height: 100dvh;
  height: var(--app-height);
  max-height: var(--app-height);
  background: var(--color-bg);
  overflow: hidden;
  width: min(100%, 960px);
  min-width: 800px;
  margin: 0 auto;
  overscroll-behavior: none;
}

/* 顶部标题栏 */
.chat-header {
  background: var(--color-primary);
  padding: calc(1rem + var(--safe-area-top)) calc(1.5rem + var(--safe-area-right)) 1rem calc(1.5rem + var(--safe-area-left));
  display: flex;
  align-items: center;
  justify-content: space-between;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
  z-index: 10;
}

.title {
  font-size: 1.5rem;
  font-weight: 600;
  color: var(--color-dark);
  margin: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.25rem;
}

.typing-indicator {
  font-size: 0.75rem;
  font-weight: 400;
  color: #666;
  animation: pulse 1.5s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

.menu-btn, .settings-btn {
  background: transparent;
  border: none;
  font-size: 1.5rem;
  padding: 0.5rem;
  cursor: pointer;
  color: var(--color-dark);
}

.menu-btn:hover, .settings-btn:hover {
  background: rgba(0, 0, 0, 0.05);
  border-radius: 8px;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 4px;
}

.checkin-btn {
  background: transparent;
  border: 2px solid #ccc;
  border-radius: 8px;
  font-size: 1rem;
  font-weight: 600;
  padding: 4px 10px;
  cursor: pointer;
  color: #bbb;
  transition: all 0.25s ease;
  line-height: 1.4;
}

.checkin-btn.active {
  border-color: #4a9edd;
  color: #4a9edd;
  background: rgba(74, 158, 221, 0.08);
}

/* 侧边栏 */
.sidebar {
  position: fixed;
  top: 0;
  left: -300px;
  width: 280px;
  height: 100vh;
  height: 100dvh;
  height: var(--app-height);
  background: white;
  box-shadow: 2px 0 10px rgba(0, 0, 0, 0.1);
  transition: left 0.3s;
  z-index: 101;
}

.sidebar.show {
  left: 0;
}

.sidebar-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.3);
  z-index: 100;
}

.sidebar-header {
  background: var(--color-primary);
  padding: calc(1rem + var(--safe-area-top)) calc(1.5rem + var(--safe-area-right)) 1rem calc(1.5rem + var(--safe-area-left));
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.sidebar-header h3 {
  margin: 0;
}

.close-btn {
  background: transparent;
  border: none;
  font-size: 2rem;
  cursor: pointer;
  padding: 0;
  width: 2rem;
  height: 2rem;
  line-height: 1;
}

.sidebar-nav {
  display: flex;
  flex-direction: column;
  padding: 1rem 0;
}

.sidebar-nav a {
  padding: 1rem 1.5rem;
  color: var(--color-dark);
  text-decoration: none;
  transition: background 0.2s;
}

.sidebar-nav a:hover {
  background: var(--color-bg-light);
}

/* 消息区域 */
.chat-messages {
  flex: 1;
  overflow-y: auto;
  padding: 1.5rem;
  background: var(--color-bg);
  min-height: 0;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  text-align: center;
  gap: 1rem;
}

.greeting {
  font-size: 1.5rem;
  font-weight: 600;
  margin: 0.5rem 0;
}

.intro {
  color: #666;
  font-size: 1.1rem;
}

/* 消息组 */
.message-group {
  margin-bottom: 1rem;
  overflow: visible;
}

.timestamp {
  text-align: center;
  color: #999;
  font-size: 0.85rem;
  margin: 1rem 0;
}

/* 消息 */
.message {
  display: flex;
  align-items: flex-start;
  margin-bottom: 0.75rem;
  gap: 0.75rem;
  overflow: visible;
}

.message.assistant {
  justify-content: flex-start;
}

.message.user {
  justify-content: flex-end;
}

.message-body {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  max-width: 70%;
  min-width: 0;
  overflow: visible;
  padding-bottom: 12px;
  padding-right: 12px;
}

/* 图片消息 - 无气泡直接展示 */
.image-message {
  display: block;
  padding: 0;
  border: 0;
  max-width: 300px;
  border-radius: 12px;
  overflow: hidden;
  cursor: pointer;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
}

.image-message img {
  width: 100%;
  display: block;
  transition: transform 0.2s;
}

.image-message:hover img {
  transform: scale(1.02);
}

.message-content-wrapper {
  position: relative;
  display: inline-block;
  overflow: visible;
}

.message-content-wrapper.user {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  overflow: visible;
}

.message-content-wrapper.assistant {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  overflow: visible;
}

.bubble-decoration {
  position: absolute;
  z-index: 2;
  pointer-events: none;
}

/* AI消息装饰：黄色星星在右下角 */
.message-content-wrapper.assistant .bubble-decoration {
  bottom: -10px;
  right: -10px;
}

/* 用户消息装饰：蓝色星星在右下角 */
.message-content-wrapper.user .bubble-decoration {
  bottom: -10px;
  right: -10px;
}

.message-content {
  padding: 0.875rem 1.125rem;
  border-radius: 16px;
  line-height: 1.6;
  text-align: left;
  background: white;
  color: #333;
  font-weight: 500;
  position: relative;
  z-index: 1;
  overflow: hidden;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.05);
}

.message-content.assistant {
  border: 2.5px solid #F4A500;
  border-radius: 4px 16px 16px 16px;
  box-shadow: 
    2px 2px 0 rgba(244, 165, 0, 0.15),
    0 2px 8px rgba(0, 0, 0, 0.05);
}

.message-content.user {
  border: 2.5px solid #6BB8D9;
  border-radius: 16px 16px 16px 4px;
  box-shadow: 
    2px 2px 0 rgba(107, 184, 217, 0.15),
    0 2px 8px rgba(0, 0, 0, 0.05);
}

/* Markdown内容样式修复 */
.message-content :deep(p) {
  margin: 0 0 0.5em 0;
}

.message-content :deep(p:last-child) {
  margin-bottom: 0;
}

.message-content :deep(ul),
.message-content :deep(ol) {
  margin: 0.5em 0;
  padding-left: 1.5em;
}

.message-content :deep(li) {
  margin: 0.25em 0;
}

.message-content :deep(pre) {
  margin: 0.5em 0;
  padding: 0.75em;
  background: #f5f5f5;
  border-radius: 8px;
  overflow-x: auto;
  font-size: 0.9em;
}

.message-content :deep(code) {
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: 0.9em;
  background: #f5f5f5;
  padding: 0.15em 0.4em;
  border-radius: 4px;
}

.message-content :deep(pre code) {
  background: none;
  padding: 0;
}

.message-content :deep(blockquote) {
  margin: 0.5em 0;
  padding-left: 1em;
  border-left: 3px solid #ddd;
  color: #666;
}

.message-content :deep(h1),
.message-content :deep(h2),
.message-content :deep(h3),
.message-content :deep(h4) {
  margin: 0.5em 0 0.25em 0;
  font-weight: 600;
}

.message-content :deep(h1) { font-size: 1.3em; }
.message-content :deep(h2) { font-size: 1.2em; }
.message-content :deep(h3) { font-size: 1.1em; }

.message-content :deep(table) {
  border-collapse: collapse;
  margin: 0.5em 0;
  width: 100%;
}

.message-content :deep(th),
.message-content :deep(td) {
  border: 1px solid #ddd;
  padding: 0.5em;
  text-align: left;
}

.message-content :deep(th) {
  background: #f5f5f5;
  font-weight: 600;
}

.message-content :deep(hr) {
  border: none;
  border-top: 1px solid #ddd;
  margin: 1em 0;
}

.message-content :deep(a) {
  color: #3b82f6;
  text-decoration: none;
}

.message-content :deep(a:hover) {
  text-decoration: underline;
}

.message-content :deep(img) {
  max-width: 100%;
  border-radius: 8px;
}

/* 确保所有内容不溢出 */
.message-content :deep(*) {
  max-width: 100%;
  word-wrap: break-word;
  overflow-wrap: break-word;
}

/* 长代码块横向滚动而非溢出 */
.message-content :deep(pre) {
  max-width: 100%;
  overflow-x: auto;
}

/* 长单词/URL换行 */
.message-content :deep(p),
.message-content :deep(li) {
  word-break: break-word;
}

.message-content.loading {
  display: flex;
  gap: 0.5rem;
  padding: 1rem 1.5rem;
  border: 2.5px solid #F4A500;
  border-radius: 4px 16px 16px 16px;
  background: white;
  box-shadow: 
    2px 2px 0 rgba(244, 165, 0, 0.15),
    0 2px 8px rgba(0, 0, 0, 0.05);
}

.tool-status-stack {
  margin-top: 0.42rem;
  display: flex;
  flex-direction: column;
  gap: 0.28rem;
}

.tool-status-line {
  padding: 0.28rem 0.48rem;
  color: #6f7281;
  background: rgba(255, 250, 238, 0.76);
  border: 1px solid rgba(244, 165, 0, 0.22);
  border-radius: 8px;
  font-size: 0.76rem;
  line-height: 1.35;
  overflow-wrap: anywhere;
  word-break: break-word;
  transition: opacity 0.25s ease, transform 0.25s ease;
}

.tool-status-line::before {
  content: "";
  display: inline-block;
  width: 0.42rem;
  height: 0.42rem;
  margin-right: 0.38rem;
  border-radius: 50%;
  background: #F4A500;
  vertical-align: 0.02rem;
  animation: statusPulse 1.6s ease-in-out infinite;
}

@keyframes statusPulse {
  0%, 100% {
    opacity: 0.45;
    transform: scale(0.78);
  }
  50% {
    opacity: 1;
    transform: scale(1);
  }
}

.loading-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #F4A500;
  animation: loading 1.4s infinite;
}

.loading-dot:nth-child(2) { animation-delay: 0.2s; }
.loading-dot:nth-child(3) { animation-delay: 0.4s; }

@keyframes loading {
  0%, 60%, 100% {
    transform: translateY(0);
    opacity: 0.5;
  }
  30% {
    transform: translateY(-10px);
    opacity: 1;
  }
}

/* 输入区域 */
.chat-input-area {
  padding: 1.5rem;
  padding-right: calc(1.5rem + var(--safe-area-right));
  padding-bottom: calc(1.5rem + var(--safe-area-bottom));
  padding-left: calc(1.5rem + var(--safe-area-left));
  background: white;
  border-top: 3px solid var(--color-primary);
  position: relative;
}

.input-divider {
  position: absolute;
  top: -3px;
  left: 0;
  right: 0;
  height: 3px;
  display: flex;
  align-items: center;
}

.divider-line {
  flex: 1;
  height: 2px;
  background: linear-gradient(to right, transparent, #FDD152 10%, #FDD152 90%, transparent);
}

.star-deco {
  position: absolute;
  left: 10px;
  top: -45px;
  animation: starFloat 3s ease-in-out infinite;
}

@keyframes starFloat {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-8px); }
}

.pending-image {
  width: fit-content;
  max-width: 100%;
  min-height: 58px;
  margin: 0 0 0.65rem 0.35rem;
  padding: 6px 8px 6px 6px;
  display: flex;
  align-items: center;
  gap: 9px;
  background: #fff;
  border: 2px solid #111;
  border-radius: 8px;
  box-shadow: 2px 2px 0 rgba(0, 0, 0, 0.14);
  color: #222;
  font-size: 0.88rem;
  font-weight: 600;
}

.pending-image-thumb {
  width: 46px;
  height: 46px;
  padding: 0;
  overflow: hidden;
  border: 0;
  border-radius: 6px;
  background: #f2f2f2;
  cursor: zoom-in;
  flex-shrink: 0;
}

.pending-image-thumb img {
  width: 100%;
  height: 100%;
  display: block;
  object-fit: cover;
}

.pending-image-remove {
  width: 32px;
  height: 32px;
  padding: 0;
  display: grid;
  place-items: center;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: #555;
  cursor: pointer;
}

.pending-image-remove:hover {
  background: #f0f0f0;
  color: #111;
}

.input-container {
  display: flex;
  gap: 0.5rem;
  align-items: flex-end;
  background: var(--color-primary);
  padding: 0.5rem;
  border-radius: 28px;
  border: 3px solid #000;
  box-shadow: 3px 3px 0 rgba(0, 0, 0, 0.2);
}

.message-input {
  flex: 1;
  min-width: 0;
  min-height: 44px;
  max-height: 120px;
  border: none;
  background: white;
  padding: 0.7rem 1.1rem;
  border-radius: 22px;
  font-family: inherit;
  font-size: 1rem;
  line-height: 1.45;
  color: #000;
  font-weight: 500;
  border: 2px solid #000;
  resize: none;
  overflow-y: hidden;
  overflow-x: hidden;
  white-space: pre-wrap;
  word-break: break-word;
}

.message-input::placeholder {
  color: #666;
}

.message-input:focus {
  outline: none;
  box-shadow: 0 0 0 2px var(--color-secondary);
}

.icon-btn {
  width: 40px;
  height: 40px;
  padding: 0;
  border: none;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s;
  flex-shrink: 0;
  background: white;
  border: 2px solid #000;
}

.icon-btn:hover:not(:disabled) {
  transform: scale(1.05);
  box-shadow: 2px 2px 0 rgba(0, 0, 0, 0.2);
}

.send-btn {
  background: var(--color-primary);
}

.send-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* 图片预览 */
.image-preview-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.9);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.image-preview-overlay img {
  max-width: 90%;
  max-height: 90%;
  object-fit: contain;
  border-radius: 8px;
}

.close-preview {
  position: absolute;
  top: 20px;
  right: 20px;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: none;
  background: rgba(255, 255, 255, 0.2);
  color: white;
  font-size: 24px;
  cursor: pointer;
}

.fade-enter-active, .fade-leave-active {
  transition: opacity 0.2s;
}

.fade-enter-from, .fade-leave-to {
  opacity: 0;
}

/* 计时器提示气泡 */
.time-warning-bubble {
  position: fixed;
  bottom: 120px;
  left: 50%;
  transform: translateX(-50%);
  background: linear-gradient(135deg, #FDD152, #F4A500);
  color: #333;
  padding: 0.75rem 1.25rem;
  border-radius: 50px;
  display: flex;
  align-items: center;
  gap: 0.5rem;
  box-shadow: 0 4px 20px rgba(244, 165, 0, 0.4);
  z-index: 100;
  font-weight: 500;
}

.warning-icon {
  font-size: 1.2rem;
}

.warning-text {
  font-size: 0.95rem;
}

.warning-time {
  background: rgba(255, 255, 255, 0.9);
  padding: 0.25rem 0.5rem;
  border-radius: 20px;
  font-weight: 700;
  font-size: 0.9rem;
  font-family: 'JetBrains Mono', monospace;
}

.slide-up-enter-active, .slide-up-leave-active {
  transition: all 0.3s ease;
}

.safety-note {
  max-width: 420px;
  margin: 0.5rem auto 0;
  color: rgba(255, 255, 255, 0.55);
  font-size: 0.78rem;
  line-height: 1.55;
}

.safety-help-btn,
.safety-help-close {
  width: 40px;
  height: 40px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid rgba(66, 72, 84, 0.18);
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.82);
  color: #424854;
  cursor: pointer;
}

.safety-help-btn:hover,
.safety-help-btn:focus-visible,
.safety-help-close:hover,
.safety-help-close:focus-visible {
  border-color: #c68b00;
  color: #8a6000;
  outline: 3px solid rgba(244, 165, 0, 0.22);
}

.safety-help-btn {
  flex: 0 0 40px;
  border-color: rgba(32, 38, 46, 0.38);
  background: rgba(255, 255, 255, 0.62);
  color: #20262e;
}

.safety-help-btn .safety-help-icon {
  flex: 0 0 20px;
  width: 20px !important;
  min-width: 20px;
  height: 20px !important;
  display: block;
  color: #20262e;
  stroke: #20262e !important;
  fill: none;
  opacity: 1;
}

.safety-help-overlay {
  position: fixed;
  inset: 0;
  z-index: 1200;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  padding: 1rem;
  background: rgba(20, 24, 31, 0.42);
}

.safety-help-sheet {
  width: min(100%, 480px);
  padding: 1.2rem;
  border: 1px solid rgba(66, 72, 84, 0.16);
  border-radius: 8px;
  background: #ffffff;
  color: #20262e;
  box-shadow: 0 18px 50px rgba(20, 24, 31, 0.24);
}

.safety-help-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1rem;
}

.safety-help-kicker {
  margin: 0 0 0.2rem;
  color: #756237;
  font-size: 0.75rem;
  font-weight: 700;
}

.safety-help-header h2 {
  margin: 0;
  font-size: 1.25rem;
  line-height: 1.3;
}

.safety-help-intro,
.safety-help-boundary {
  margin: 0.9rem 0;
  color: #535b66;
  font-size: 0.88rem;
  line-height: 1.55;
}

.safety-action {
  width: 100%;
  min-height: 56px;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-top: 0.65rem;
  padding: 0.7rem 0.85rem;
  border: 1px solid #d9dde3;
  border-radius: 6px;
  background: #f8f9fb;
  color: #20262e;
  text-align: left;
  text-decoration: none;
  cursor: pointer;
}

.safety-action span {
  display: flex;
  flex-direction: column;
  gap: 0.12rem;
}

.safety-action small {
  color: #646d78;
  font-size: 0.76rem;
}

.safety-action:hover,
.safety-action:focus-visible {
  border-color: #c68b00;
  background: #fffaf0;
  outline: 3px solid rgba(244, 165, 0, 0.18);
}

.emergency-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.65rem;
  margin-top: 0.65rem;
}

.emergency-actions a {
  min-height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.45rem;
  padding: 0.65rem;
  border: 1px solid #b4232d;
  border-radius: 6px;
  background: #fff5f5;
  color: #8e1821;
  font-weight: 700;
  text-decoration: none;
}

.emergency-actions a:hover,
.emergency-actions a:focus-visible {
  background: #ffe7e8;
  outline: 3px solid rgba(180, 35, 45, 0.18);
}

.slide-up-enter-from, .slide-up-leave-to {
  opacity: 0;
  transform: translate(-50%, 20px);
}

/* 聊天结束遮罩 */
.chat-ended-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.85);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  backdrop-filter: blur(8px);
}

.ended-card {
  background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
  border-radius: 24px;
  padding: 3rem;
  text-align: center;
  max-width: 400px;
  border: 2px solid rgba(253, 209, 82, 0.3);
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
}

.ended-icon {
  font-size: 4rem;
  margin-bottom: 1rem;
}

.ended-card h2 {
  color: #FDD152;
  margin: 0 0 1rem 0;
  font-size: 1.5rem;
}

.ended-card p {
  color: rgba(255, 255, 255, 0.8);
  margin: 0 0 0.5rem 0;
  font-size: 1rem;
  line-height: 1.6;
}

.ended-hint {
  color: rgba(255, 255, 255, 0.5) !important;
  font-size: 0.85rem !important;
  margin-top: 1rem !important;
}

.ended-btn {
  margin-top: 1.5rem;
  background: linear-gradient(135deg, #FDD152, #F4A500);
  color: #1a1a2e;
  border: none;
  padding: 0.875rem 2rem;
  border-radius: 50px;
  font-size: 1rem;
  font-weight: 600;
  cursor: pointer;
  transition: transform 0.2s, box-shadow 0.2s;
}

.ended-btn:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 20px rgba(253, 209, 82, 0.4);
}

.ended-btn.primary {
  background: linear-gradient(135deg, #F59E0B, #D97706);
  color: #fff;
  margin-top: 1.5rem;
}

.ended-btn.primary:hover {
  box-shadow: 0 8px 20px rgba(245, 158, 11, 0.4);
}

.ended-btn.secondary {
  background: transparent;
  color: rgba(255, 255, 255, 0.7);
  border: 1px solid rgba(255, 255, 255, 0.3);
  margin-top: 0.75rem;
}

.ended-btn.secondary:hover {
  background: rgba(255, 255, 255, 0.1);
  box-shadow: none;
}

/* 移动端适配 */
@media (max-width: 768px) {
  .chat-page {
    width: 100%;
    min-width: 0;
  }

  .chat-header {
    padding: calc(0.875rem + var(--safe-area-top)) calc(0.875rem + var(--safe-area-right)) 0.875rem calc(0.875rem + var(--safe-area-left));
  }

  .header-right {
    gap: 2px;
  }

  .checkin-btn {
    padding: 4px 8px;
  }
  
  .image-message {
    max-width: 200px;
  }
  
  .sidebar {
    width: 80%;
    max-width: 300px;
  }
  
  .chat-messages {
    padding: 1rem 0.875rem;
  }

  .chat-input-area {
    padding: 1rem 0.75rem;
    padding-right: calc(0.75rem + var(--safe-area-right));
    padding-bottom: calc(1rem + var(--safe-area-bottom));
    padding-left: calc(0.75rem + var(--safe-area-left));
  }
  
  .input-container {
    padding: 0.375rem;
    gap: 0.375rem;
  }
  
  .message-input {
    min-width: 0;
    min-height: 42px;
    padding: 0.625rem 0.95rem;
    font-size: 16px;
    line-height: 1.4;
  }
  
  .icon-btn {
    width: 36px;
    height: 36px;
    flex-shrink: 0;
  }
  
  .message-body {
    max-width: min(84vw, 80%);
    padding-bottom: 10px;
    padding-right: 10px;
  }
}

/* 窄屏手机适配 */
@media (max-width: 400px) {
  .chat-header {
    padding: calc(0.75rem + var(--safe-area-top)) calc(0.625rem + var(--safe-area-right)) 0.75rem calc(0.625rem + var(--safe-area-left));
  }

  .title {
    font-size: 1.2rem;
  }

  .chat-messages {
    padding: 0.875rem 0.625rem;
  }

  .chat-input-area {
    padding: 0.75rem 0.5rem;
    padding-right: calc(0.5rem + var(--safe-area-right));
    padding-bottom: calc(0.75rem + var(--safe-area-bottom));
    padding-left: calc(0.5rem + var(--safe-area-left));
  }
  
  .input-container {
    padding: 0.25rem;
    gap: 0.25rem;
  }
  
  .message-input {
    min-height: 40px;
    padding: 0.5rem 0.75rem;
    font-size: 16px;
    line-height: 1.35;
  }
  
  .icon-btn {
    width: 32px;
    height: 32px;
  }
  
  .icon-btn svg {
    width: 18px;
    height: 18px;
  }
  
  .star-deco {
    display: none;
  }
  
  .message-body {
    max-width: calc(100vw - 92px);
  }
  
  .message-content {
    padding: 0.75rem 1rem;
    font-size: 0.95rem;
  }
}
</style>
