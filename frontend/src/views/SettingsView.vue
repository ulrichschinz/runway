<template>
  <AppShell>
    <div class="max-w-2xl mx-auto px-4 py-8 space-y-6">

      <h2 class="text-xl font-semibold text-gray-800 dark:text-gray-100">Account</h2>

      <!-- Profile -->
      <div class="bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 p-6">
        <h3 class="text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-4">Profile</h3>
        <div class="flex items-start gap-4">
          <div class="w-12 h-12 rounded-full bg-indigo-100 dark:bg-indigo-900 flex items-center justify-center text-indigo-600 dark:text-indigo-300 font-bold text-lg shrink-0">
            {{ auth.username?.[0]?.toUpperCase() }}
          </div>
          <div class="flex-1 space-y-3">
            <div>
              <p class="font-medium text-gray-800 dark:text-gray-100">{{ auth.username }}</p>
              <p class="text-xs text-gray-400 capitalize">{{ auth.role }} account</p>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label class="block text-xs text-gray-500 dark:text-gray-400 mb-1">Full name</label>
                <input v-model="profileForm.full_name" type="text" placeholder="Your name"
                  class="w-full rounded-lg border border-gray-200 dark:border-gray-600 bg-gray-50 dark:bg-gray-900 px-3 py-2 text-sm text-gray-800 dark:text-gray-100 focus:outline-hidden focus:ring-2 focus:ring-indigo-500" />
              </div>
              <div>
                <label class="block text-xs text-gray-500 dark:text-gray-400 mb-1">Email address</label>
                <input v-model="profileForm.email" type="email" placeholder="you@example.com"
                  class="w-full rounded-lg border border-gray-200 dark:border-gray-600 bg-gray-50 dark:bg-gray-900 px-3 py-2 text-sm text-gray-800 dark:text-gray-100 focus:outline-hidden focus:ring-2 focus:ring-indigo-500" />
              </div>
            </div>
            <div class="flex items-center gap-3">
              <button @click="saveProfile"
                class="px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-medium transition-colors">
                Save
              </button>
              <span v-if="profileSaved" class="text-xs text-green-500">Saved!</span>
              <span v-if="profileError" class="text-xs text-red-500">{{ profileError }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Change Password -->
      <div class="bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 p-6">
        <h3 class="text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-1">Change Password</h3>
        <p class="text-sm text-gray-400 dark:text-gray-500 mb-4">
          Changing your password signs out every other session. Your API key keeps working until you regenerate it below.
        </p>
        <p v-if="pwRequired" class="text-xs text-red-600 dark:text-red-400 mb-3" role="status">
          Please set a new password now. Your current one was only checked up to its first 72 bytes; after a transition period it will stop signing you in.
        </p>
        <div class="space-y-3 max-w-sm">
          <div>
            <label class="block text-xs text-gray-500 dark:text-gray-400 mb-1">Current password</label>
            <input v-model="pwForm.current" type="password"
              class="w-full rounded-lg border border-gray-200 dark:border-gray-600 bg-gray-50 dark:bg-gray-900 px-3 py-2 text-sm text-gray-800 dark:text-gray-100 focus:outline-hidden focus:ring-2 focus:ring-indigo-500" />
          </div>
          <div>
            <label class="block text-xs text-gray-500 dark:text-gray-400 mb-1">New password</label>
            <input v-model="pwForm.next" type="password"
              class="w-full rounded-lg border border-gray-200 dark:border-gray-600 bg-gray-50 dark:bg-gray-900 px-3 py-2 text-sm text-gray-800 dark:text-gray-100 focus:outline-hidden focus:ring-2 focus:ring-indigo-500" />
          </div>
          <div>
            <label class="block text-xs text-gray-500 dark:text-gray-400 mb-1">Confirm new password</label>
            <input v-model="pwForm.confirm" type="password"
              class="w-full rounded-lg border border-gray-200 dark:border-gray-600 bg-gray-50 dark:bg-gray-900 px-3 py-2 text-sm text-gray-800 dark:text-gray-100 focus:outline-hidden focus:ring-2 focus:ring-indigo-500" />
          </div>
          <div class="flex items-center gap-3 pt-1">
            <button @click="changePassword"
              class="px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-medium transition-colors">
              Update password
            </button>
            <span v-if="pwSaved" class="text-xs text-green-500">Password updated. Every other session was signed out; your API key still works &mdash; regenerate it below if it may be compromised.</span>
            <span v-if="pwError" class="text-xs text-red-500">{{ pwError }}</span>
          </div>
        </div>
      </div>

      <!-- API Key -->
      <div class="bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 p-6">
        <h3 class="text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-1">API Key</h3>
        <p class="text-sm text-gray-400 dark:text-gray-500 mb-4">
          Use this key to authenticate via <code class="bg-gray-100 dark:bg-gray-700 px-1 rounded-sm text-xs">X-Api-Key</code> header or with the MCP server — no login required.
        </p>

        <div v-if="apiKey" class="space-y-3">
          <div class="flex items-center gap-2">
            <code class="flex-1 block bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-600 rounded-lg px-3 py-2 text-sm font-mono text-gray-700 dark:text-gray-200 overflow-x-auto"
              >{{ revealed ? apiKey : '•'.repeat(32) }}</code
            >
            <button @click="revealed = !revealed" class="p-2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200" :title="revealed ? 'Hide' : 'Reveal'">
              <svg v-if="!revealed" class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"/></svg>
              <svg v-else class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21"/></svg>
            </button>
            <button @click="copyKey" class="p-2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200" title="Copy">
              <svg v-if="!copied" class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"/></svg>
              <svg v-else class="w-5 h-5 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/></svg>
            </button>
          </div>

          <div class="flex items-center gap-3">
            <button v-if="!confirmRegen" @click="confirmRegen = true"
              class="text-sm text-red-500 hover:text-red-700 dark:hover:text-red-400">
              Regenerate key…
            </button>
            <template v-else>
              <span class="text-sm text-red-500">Regenerate? The old key will stop working immediately.</span>
              <button @click="doRegenerate" class="text-sm font-medium text-red-600 hover:text-red-800 dark:hover:text-red-400">Confirm</button>
              <button @click="confirmRegen = false" class="text-sm text-gray-400 hover:text-gray-600">Cancel</button>
            </template>
          </div>
        </div>

        <p v-else class="text-sm text-gray-400">Loading…</p>
      </div>

      <!-- Connect Claude -->
      <div class="bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 p-6">
        <h3 class="text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-1">Connect Claude</h3>
        <p class="text-sm text-gray-400 dark:text-gray-500 mb-4">
          Four steps, once per machine. Afterwards Claude reaches this Runway over MCP, and the skill
          knows how to run a daily or weekly review.
        </p>

        <ol class="space-y-4">
          <li v-for="(step, i) in connectSteps" :key="step.id">
            <p class="text-sm text-gray-700 dark:text-gray-200 mb-1">
              <span class="text-gray-400 dark:text-gray-500">{{ i + 1 }}.</span> {{ step.title }}
            </p>
            <div class="relative">
              <pre class="bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-600 rounded-lg p-3 pr-10 text-xs font-mono text-gray-700 dark:text-gray-200 overflow-x-auto whitespace-pre">{{ stepText(step) }}</pre>
              <button @click="copy(step.text, step.id)" class="absolute top-2 right-2 p-1.5 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200 bg-gray-50 dark:bg-gray-900 rounded-sm" title="Copy">
                <svg v-if="copiedKey !== step.id" class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"/></svg>
                <svg v-else class="w-4 h-4 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/></svg>
              </button>
            </div>
            <p v-if="step.id === 'key' && !revealed" class="text-xs text-gray-400 dark:text-gray-500 mt-1">
              The key is hidden above; copying takes the real one. Reveal it with the eye in the API Key card.
            </p>
            <p v-if="step.id === 'skill'" class="text-xs text-gray-400 dark:text-gray-500 mt-1">
              Or, for any other client that can send a fixed <code class="bg-gray-100 dark:bg-gray-700 px-1 rounded-sm">X-Api-Key</code> header:
              <a :href="skillZip" download class="text-indigo-600 dark:text-indigo-400 hover:underline">download the skill (.zip)</a> —
              the copy that matches the version this server speaks. The skill is useless without the Runway
              MCP server connected in the same client.
            </p>
          </li>
        </ol>

        <div class="mt-5 pt-4 border-t border-gray-100 dark:border-gray-700 space-y-2 text-xs text-gray-400 dark:text-gray-500">
          <p>
            Permissions and the optional profile: section 2 and 5 of
            <code class="bg-gray-100 dark:bg-gray-700 px-1 rounded-sm">references/setup.md</code> in the skill.
          </p>
          <p>
            Tell a repository which project it is — one line in its CLAUDE.md or AGENTS.md:
            <code class="bg-gray-100 dark:bg-gray-700 px-1 rounded-sm">{{ projectLine }}</code>
          </p>
          <p>
            Later, to update the skill:
            <code class="bg-gray-100 dark:bg-gray-700 px-1 rounded-sm">{{ pluginUpdate }}</code>
          </p>
        </div>
      </div>

      <!-- MCP Setup -->
      <div class="bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 p-6">
        <h3 class="text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-1">MCP Server</h3>
        <p class="text-sm text-gray-400 dark:text-gray-500 mb-4">
          Connect any MCP-compatible client to Runway over Streamable HTTP, at
          <code class="bg-gray-100 dark:bg-gray-700 px-1 rounded-sm text-xs">{{ mcpEndpoint }}</code>.
        </p>

        <div class="flex gap-1 mb-3 border-b border-gray-100 dark:border-gray-700">
          <button v-for="t in tabs" :key="t"
            @click="activeTab = t"
            class="px-3 py-1.5 text-sm rounded-t"
            :class="activeTab === t
              ? 'text-indigo-600 border-b-2 border-indigo-500 font-medium'
              : 'text-gray-400 hover:text-gray-600 dark:hover:text-gray-300'">
            {{ t }}
          </button>
        </div>

        <div class="relative">
          <pre class="bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-600 rounded-lg p-4 text-xs font-mono text-gray-700 dark:text-gray-200 overflow-x-auto whitespace-pre">{{ snippets[activeTab] }}</pre>
          <button @click="copySnippet" class="absolute top-2 right-2 p-1.5 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200 bg-gray-50 dark:bg-gray-900 rounded-sm" title="Copy">
            <svg v-if="!snippetCopied" class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"/></svg>
            <svg v-else class="w-4 h-4 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/></svg>
          </button>
        </div>
      </div>

      <!-- Admin -->
      <template v-if="auth.role === 'admin'">

        <!-- Site Settings -->
        <div class="bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 p-6">
          <h3 class="text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-4">Site Settings</h3>
          <div class="flex items-center justify-between">
            <div>
              <p class="text-sm font-medium text-gray-800 dark:text-gray-100">Allow registration</p>
              <p class="text-xs text-gray-400 mt-0.5">When disabled, new users cannot create accounts.</p>
            </div>
            <button @click="toggleRegistration"
              :class="adminSettings.allow_registration ? 'bg-indigo-600' : 'bg-gray-200 dark:bg-gray-700'"
              class="relative inline-flex h-6 w-11 shrink-0 rounded-full transition-colors focus:outline-hidden focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2">
              <span :class="adminSettings.allow_registration ? 'translate-x-5' : 'translate-x-0'"
                class="inline-block h-6 w-6 transform rounded-full bg-white shadow-sm transition-transform" />
            </button>
          </div>
          <p v-if="adminSaved" class="text-xs text-green-500 mt-3">Settings saved.</p>
        </div>

        <!-- User Management -->
        <div class="bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 p-6">
          <h3 class="text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-4">Users</h3>
          <div class="divide-y divide-gray-100 dark:divide-gray-700">
            <div v-for="u in adminUsers" :key="u.username"
              class="flex items-center justify-between py-3 first:pt-0 last:pb-0">
              <div>
                <p class="text-sm font-medium text-gray-800 dark:text-gray-100">{{ u.username }}</p>
                <p v-if="u.full_name || u.email" class="text-xs text-gray-400">{{ [u.full_name, u.email].filter(Boolean).join(' · ') }}</p>
              </div>
              <div class="flex items-center gap-3">
                <span :class="u.role === 'admin' ? 'bg-indigo-100 dark:bg-indigo-900 text-indigo-700 dark:text-indigo-300' : 'bg-gray-100 dark:bg-gray-700 text-gray-500 dark:text-gray-400'"
                  class="text-xs px-2 py-0.5 rounded-full font-medium">
                  {{ u.role }}
                </span>
                <button v-if="u.username !== auth.username"
                  @click="toggleUserRole(u)"
                  class="text-xs text-gray-400 hover:text-indigo-600 dark:hover:text-indigo-400 transition-colors">
                  {{ u.role === 'admin' ? 'Demote' : 'Promote' }}
                </button>
                <span v-else class="text-xs text-gray-300 dark:text-gray-600">you</span>
              </div>
            </div>
            <p v-if="!adminUsers.length" class="text-sm text-gray-400 py-2">Loading…</p>
          </div>
        </div>

      </template>

    </div>
  </AppShell>
</template>

<script setup>
import { ref, computed, onMounted, reactive } from 'vue'
import { useRoute } from 'vue-router'
import AppShell from '../components/AppShell.vue'
import { useAuthStore } from '../stores/auth.js'
import client from '../api/client.js'
import { passwordProblem } from '../shared/passwordPolicy.js'
import { mcpSnippets, mcpUrl } from '../shared/mcpSnippets.js'
import { PLUGIN_UPDATE, RUNWAY_PROJECT_LINE, connectClaudeSteps, skillZipUrl } from '../shared/claudeConnect.js'

const auth = useAuthStore()

// --- Profile ---
const profileForm = reactive({ full_name: auth.fullName, email: auth.email })
const profileSaved = ref(false)
const profileError = ref('')

async function saveProfile() {
  profileError.value = ''
  try {
    const { data } = await client.put('/auth/me', { full_name: profileForm.full_name, email: profileForm.email })
    auth.fullName = data.full_name
    auth.email = data.email
    profileSaved.value = true
    setTimeout(() => (profileSaved.value = false), 2000)
  } catch (e) {
    profileError.value = e.response?.data?.detail || 'Failed to save'
  }
}

// --- Password ---
const pwForm = reactive({ current: '', next: '', confirm: '' })
const pwSaved = ref(false)
const pwError = ref('')
// Sent here by the login (SEC-006): a bcrypt-era password of 72 bytes or more must be replaced.
const pwRequired = useRoute().query.password === 'change'

async function changePassword() {
  pwError.value = ''
  if (!pwForm.next) { pwError.value = 'New password cannot be empty'; return }
  if (pwForm.next !== pwForm.confirm) { pwError.value = 'Passwords do not match'; return }
  if (passwordProblem(pwForm.next, { isNew: true })) { pwError.value = 'A new password needs 8 to 1024 bytes (an umlaut counts as two).'; return }
  try {
    const { data } = await client.put('/auth/password', { current_password: pwForm.current, new_password: pwForm.next })
    // Every earlier session ended with the change, this one too; keep the token it returned.
    if (data?.access_token) auth.adoptToken(data.access_token)
    pwForm.current = ''
    pwForm.next = ''
    pwForm.confirm = ''
    pwSaved.value = true
    setTimeout(() => (pwSaved.value = false), 2000)
  } catch (e) {
    // A 422 is the password rule (SEC-006), and its detail is pydantic's list, not a sentence.
    const detail = e.response?.data?.detail
    pwError.value = e.response?.status === 422
      // The server's own sentence where it gives one: the rule has parts no local check knows
      // (no NUL; shorter than 72 bytes in the week after an upgrade).
      ? (Array.isArray(detail) && typeof detail[0]?.msg === 'string' && detail[0].msg)
        || 'A new password needs 8 to 1024 bytes (an umlaut counts as two).'
      : (typeof detail === 'string' && detail) || 'Failed to update password'
  }
}

// --- API Key ---
const apiKey = ref(null)
const revealed = ref(false)
const copied = ref(false)
const confirmRegen = ref(false)

onMounted(async () => {
  const [{ data: keyData }] = await Promise.all([
    client.get('/auth/apikey'),
    auth.fetchMe(),
  ])
  apiKey.value = keyData.api_key
  // The profile is no longer cached in storage (brief 0075): fill the form from /auth/me's answer.
  if (!profileForm.full_name) profileForm.full_name = auth.fullName
  if (!profileForm.email) profileForm.email = auth.email
  if (auth.role === 'admin') loadAdminSettings()
})

async function doRegenerate() {
  const { data } = await client.post('/auth/apikey/regenerate')
  apiKey.value = data.api_key
  revealed.value = true
  confirmRegen.value = false
}

function copyKey() {
  navigator.clipboard.writeText(apiKey.value)
  copied.value = true
  setTimeout(() => (copied.value = false), 2000)
}

// --- Connect Claude ---
// The steps come from the shared layer so they are tested and pinned against the skill's
// own setup.md; this component only renders them and masks the one that holds the key.
const copiedKey = ref('')
const connectSteps = computed(() => connectClaudeSteps(window.location.origin, apiKey.value))
const skillZip = computed(() => skillZipUrl(window.location.origin))
const projectLine = RUNWAY_PROJECT_LINE
const pluginUpdate = PLUGIN_UPDATE.split('\n').join(' && ')

function copy(text, key) {
  navigator.clipboard.writeText(text)
  copiedKey.value = key
  setTimeout(() => { if (copiedKey.value === key) copiedKey.value = '' }, 2000)
}

/** What is shown. Copying always takes `step.text`; only the display is masked. */
function stepText(step) {
  if (!step.containsSecret || revealed.value || !apiKey.value) return step.text
  return step.text.split(apiKey.value).join('•'.repeat(32))
}

// --- MCP snippets ---
const snippetCopied = ref(false)
const activeTab = ref('Claude Code')
const tabs = ['Claude Code', 'Claude Desktop', 'curl']

function copySnippet() {
  navigator.clipboard.writeText(snippets.value[activeTab.value])
  snippetCopied.value = true
  setTimeout(() => (snippetCopied.value = false), 2000)
}

const mcpEndpoint = computed(() => mcpUrl(window.location.origin))
const snippets = computed(() => mcpSnippets(window.location.origin, apiKey.value))

// --- Admin ---
const adminSettings = reactive({ allow_registration: true })
const adminSaved = ref(false)
const adminUsers = ref([])

async function loadAdminSettings() {
  const [{ data: s }, { data: u }] = await Promise.all([
    client.get('/admin/settings'),
    client.get('/admin/users'),
  ])
  adminSettings.allow_registration = s.allow_registration
  adminUsers.value = u
}

async function toggleRegistration() {
  adminSettings.allow_registration = !adminSettings.allow_registration
  await client.put('/admin/settings', { allow_registration: adminSettings.allow_registration })
  adminSaved.value = true
  setTimeout(() => (adminSaved.value = false), 2000)
}

async function toggleUserRole(u) {
  const newRole = u.role === 'admin' ? 'user' : 'admin'
  const { data } = await client.put(`/admin/users/${u.username}/role`, { role: newRole })
  const idx = adminUsers.value.findIndex(x => x.username === u.username)
  if (idx !== -1) adminUsers.value[idx] = data
}
</script>
