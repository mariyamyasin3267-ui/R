{% extends "base.html" %}
{% block title %}হিস্ট্রি ও ট্রানজেকশন — RushEarn{% endblock %}

{% block content %}
<div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-5">
  <div>
    <h1 class="text-2xl font-bold text-gray-900 flex items-center gap-2">
      <i class="fa-solid fa-clock-rotate-left text-orange-500"></i> লেনদেন ও উইথড্র হিস্ট্রি
    </h1>
    <p class="text-xs sm:text-sm text-gray-500 mt-0.5">আপনার প্রতিটি আয়, বোনাস এবং উইথড্র রিকোয়েস্টের বিস্তারিত</p>
  </div>

  <!-- টগল সুইচ (Transactions / Withdrawals / Tasks) -->
  <div class="inline-flex p-1 bg-orange-100/70 rounded-2xl border border-orange-200/70 self-start sm:self-auto">
    <button type="button" onclick="switchTab('tx')" id="tabBtn-tx"
            class="px-3.5 py-2 rounded-xl text-xs font-bold bg-white text-orange-600 shadow-xs transition">
      <i class="fa-solid fa-receipt mr-1"></i> ট্রানজেকশন
    </button>
    <button type="button" onclick="switchTab('wd')" id="tabBtn-wd"
            class="px-3.5 py-2 rounded-xl text-xs font-bold text-gray-600 hover:text-orange-600 transition">
      <i class="fa-solid fa-wallet mr-1"></i> উইথড্র হিস্ট্রি
    </button>
    <button type="button" onclick="switchTab('tk')" id="tabBtn-tk"
            class="px-3.5 py-2 rounded-xl text-xs font-bold text-gray-600 hover:text-orange-600 transition">
      <i class="fa-solid fa-list-check mr-1"></i> টাস্ক
    </button>
  </div>
</div>

<!-- ট্যাব ১: সব ট্রানজেকশন -->
<div id="tabPanel-tx" class="bg-white rounded-3xl p-5 border border-orange-100 shadow-xs">
  <div class="flex flex-wrap items-center justify-between gap-2 mb-4 pb-3 border-b border-gray-100">
    <h2 class="font-bold text-gray-800 text-sm sm:text-base">সকল ওয়ালেট ট্রানজেকশন ({{ transactions|length }})</h2>
    <div class="flex gap-1.5 text-[11px]">
      <button type="button" onclick="filterTx('all', this)" class="tx-filter px-2.5 py-1 rounded-lg bg-orange-500 text-white font-bold">সব</button>
      <button type="button" onclick="filterTx('credit', this)" class="tx-filter px-2.5 py-1 rounded-lg bg-gray-100 text-gray-600 font-bold">আয় (+)</button>
      <button type="button" onclick="filterTx('debit', this)" class="tx-filter px-2.5 py-1 rounded-lg bg-gray-100 text-gray-600 font-bold">খরচ/উইথড্র (-)</button>
    </div>
  </div>

  {% if transactions %}
  <div class="divide-y divide-gray-100">
    {% for tx in transactions %}
    {% set is_credit = tx.amount|float >= 0 %}
    <div class="tx-row py-3.5 flex items-center justify-between gap-3" data-flow="{% if is_credit %}credit{% else %}debit{% endif %}">
      <div class="flex items-center gap-3 min-w-0">
        <div class="w-10 h-10 rounded-2xl shrink-0 flex items-center justify-center text-sm {% if is_credit %}bg-emerald-50 text-emerald-600{% else %}bg-red-50 text-red-500{% endif %}">
          <i class="fa-solid {% if is_credit %}fa-arrow-down{% else %}fa-arrow-up{% endif %}"></i>
        </div>
        <div class="min-w-0">
          <p class="text-sm font-bold text-gray-800 truncate">{{ tx.description }}</p>
          <p class="text-[11px] text-gray-400 uppercase">{{ tx.type }} • {{ tx.created_at[:10] }}</p>
        </div>
      </div>

      <div class="flex items-center gap-2.5 shrink-0">
        <span class="text-sm font-bold {% if is_credit %}text-emerald-600{% else %}text-red-500{% endif %}">
          {% if is_credit %}+{% endif %}{{ "%.2f"|format(tx.amount) }}৳
        </span>
        <button type="button" onclick="openDetailModal(this)"
                data-kind="tx"
                data-title="{{ tx.description }}"
                data-type="{{ tx.type|upper }}"
                data-amount="{% if is_credit %}+{% endif %}{{ '%.2f'|format(tx.amount) }}৳"
                data-positive="{{ 'yes' if is_credit else 'no' }}"
                data-date="{{ tx.created_at[:19].replace('T', ' ') }}"
                data-ref="{{ tx.id }}"
                data-note="ওয়ালেট লেজারে সংরক্ষিত সফল এন্ট্রি"
                class="px-2.5 py-1.5 rounded-xl bg-orange-50 hover:bg-orange-100 text-orange-600 text-[11px] font-bold border border-orange-200/70 transition">
          Details
        </button>
      </div>
    </div>
    {% endfor %}
  </div>
  {% else %}
  <p class="text-center text-sm text-gray-400 py-10">এখনো কোনো ট্রানজেকশন হয়নি।</p>
  {% endif %}
</div>

<!-- ট্যাব ২: উইথড্র হিস্ট্রি (Number Masked + Details Popup) -->
<div id="tabPanel-wd" class="hidden bg-white rounded-3xl p-5 border border-orange-100 shadow-xs">
  <div class="flex items-center justify-between mb-4 pb-3 border-b border-gray-100">
    <h2 class="font-bold text-gray-800 text-sm sm:text-base">উইথড্র রিকোয়েস্ট সমূহ ({{ withdrawals|default([])|length }})</h2>
    <a href="/withdraw" class="text-xs font-bold text-orange-600 hover:underline">+ নতুন উইথড্র</a>
  </div>

  {% if withdrawals %}
  <div class="divide-y divide-gray-100">
    {% for w in withdrawals %}
    {% set num = w.account_number|string %}
    {% set masked = (num[:3] ~ '*****' ~ num[-3:]) if num|length >= 7 else (num[:2] ~ '***' ~ num[-2:]) %}
    <div class="py-3.5 flex items-center justify-between gap-3">
      <div class="flex items-center gap-3 min-w-0">
        <div class="w-10 h-10 rounded-2xl shrink-0 bg-orange-50 text-orange-600 flex items-center justify-center text-base font-bold uppercase">
          <i class="fa-solid fa-building-columns"></i>
        </div>
        <div class="min-w-0">
          <div class="flex items-center gap-2">
            <p class="text-sm font-bold text-gray-900 uppercase">{{ w.method }}</p>
            <span class="px-2 py-0.5 rounded-full text-[10px] font-bold
              {% if w.status == 'approved' %}bg-emerald-50 text-emerald-600
              {% elif w.status == 'rejected' %}bg-red-50 text-red-500
              {% else %}bg-amber-50 text-amber-600{% endif %}">
              {{ w.status|upper }}
            </span>
          </div>
          <p class="text-xs font-semibold text-gray-500 tracking-wider mt-0.5">
            <i class="fa-solid fa-shield-halved text-[10px] text-orange-400 mr-1"></i>{{ masked }}
          </p>
        </div>
      </div>

      <div class="flex items-center gap-2.5 shrink-0">
        <div class="text-right">
          <p class="text-sm font-bold text-gray-900">{{ "%.2f"|format(w.amount) }}৳</p>
          <p class="text-[10px] text-gray-400">{{ w.created_at[:10] }}</p>
        </div>
        <button type="button" onclick="openDetailModal(this)"
                data-kind="withdraw"
                data-title="{{ w.method|upper }} উইথড্র রিকোয়েস্ট"
                data-status="{{ w.status }}"
                data-amount="{{ '%.2f'|format(w.amount) }}৳"
                data-masked="{{ masked }}"
                data-fullnum="{{ w.account_number }}"
                data-note="{{ w.admin_note if w.admin_note else 'উইথড্র রিকোয়েস্ট প্রক্রিয়াধীন' }}"
                data-date="{{ w.created_at[:19].replace('T', ' ') }}"
                data-processed="{{ w.processed_at[:19].replace('T', ' ') if w.processed_at else 'অপেক্ষমাণ' }}"
                data-ref="{{ w.id }}"
                class="px-3 py-1.5 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 text-white text-[11px] font-bold shadow-xs hover:opacity-95 transition">
          Details
        </button>
      </div>
    </div>
    {% endfor %}
  </div>
  {% else %}
  <p class="text-center text-sm text-gray-400 py-10">এখনো কোনো উইথড্র রিকোয়েস্ট করেননি।</p>
  {% endif %}
</div>

<!-- ট্যাব ৩: টাস্ক সাবমিশন -->
<div id="tabPanel-tk" class="hidden bg-white rounded-3xl p-5 border border-orange-100 shadow-xs">
  <h2 class="font-bold text-gray-800 text-sm sm:text-base mb-4 pb-3 border-b border-gray-100">টাস্ক সাবমিশন স্ট্যাটাস</h2>
  {% if task_submissions %}
  <div class="divide-y divide-gray-100">
    {% for sub in task_submissions %}
    <div class="py-3.5 flex items-center justify-between gap-3">
      <div>
        <p class="text-sm font-bold text-gray-800">{{ sub.tasks.title if sub.tasks else 'Task #' ~ sub.task_id }}</p>
        <p class="text-[11px] text-gray-400">রেট: {{ sub.reward_amount }}৳ • {{ sub.created_at[:10] }}</p>
      </div>
      <span class="px-2.5 py-1 rounded-full text-[11px] font-bold
        {% if sub.status == 'approved' %}bg-emerald-50 text-emerald-600
        {% elif sub.status == 'rejected' %}bg-red-50 text-red-500
        {% else %}bg-amber-50 text-amber-600{% endif %}">
        {{ sub.status|upper }}
      </span>
    </div>
    {% endfor %}
  </div>
  {% else %}
  <p class="text-center text-sm text-gray-400 py-10">এখনো কোনো টাস্ক সাবমিট করেননি।</p>
  {% endif %}
</div>

<!-- সুন্দর Details Popup Modal -->
<div id="detailModal" onclick="if(event.target===this) closeDetailModal()"
     class="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs hidden items-center justify-center p-4">
  <div class="bg-white rounded-3xl max-w-md w-full overflow-hidden shadow-2xl border border-orange-100 animate-[fadeIn_0.2s_ease]">
    <!-- Top Gradient Banner -->
    <div class="bg-gradient-to-r from-orange-500 to-amber-500 p-5 text-white flex items-center justify-between">
      <div class="flex items-center gap-3">
        <div class="w-11 h-11 rounded-2xl bg-white/20 flex items-center justify-center text-xl">
          <i class="fa-solid fa-file-invoice-dollar" id="modalIcon"></i>
        </div>
        <div>
          <p class="text-[11px] text-orange-100 font-semibold uppercase" id="modalKindLabel">বিস্তারিত তথ্য</p>
          <h3 class="font-bold text-base leading-tight" id="modalTitle">Details</h3>
        </div>
      </div>
      <button onclick="closeDetailModal()" class="w-8 h-8 rounded-xl bg-white/20 hover:bg-white/30 text-white flex items-center justify-center">
        <i class="fa-solid fa-xmark"></i>
      </button>
    </div>

    <!-- Modal Body -->
    <div class="p-6 space-y-4">
      <div class="text-center py-3 rounded-2xl bg-orange-50/70 border border-orange-100">
        <p class="text-xs text-gray-500 font-semibold">পরিমাণ</p>
        <p class="text-3xl font-bold text-gray-900 mt-0.5" id="modalAmount">0.00৳</p>
        <span id="modalStatusBadge" class="inline-block mt-2 px-3 py-0.5 rounded-full text-[11px] font-bold"></span>
      </div>

      <div class="space-y-2.5 text-xs sm:text-sm">
        <!-- Account Number Row (Only for Withdrawals) -->
        <div id="modalNumberRow" class="hidden justify-between items-center py-2 border-b border-gray-100">
          <span class="text-gray-500">অ্যাকাউন্ট নম্বর</span>
          <div class="flex items-center gap-2">
            <span class="font-bold text-gray-900 tracking-wider" id="modalNumText"></span>
            <button type="button" onclick="toggleMaskInModal()" class="text-orange-500 hover:text-orange-600 text-xs" title="দেখুন/লুকান">
              <i class="fa-solid fa-eye" id="modalEyeIcon"></i>
            </button>
          </div>
        </div>

        <div class="flex justify-between items-start gap-4 py-2 border-b border-gray-100">
          <span class="text-gray-500 shrink-0">বিস্তারিত / নোট</span>
          <span class="font-semibold text-gray-800 text-right" id="modalNote">-</span>
        </div>

        <div class="flex justify-between items-center py-2 border-b border-gray-100">
          <span class="text-gray-500">সময় ও তারিখ</span>
          <span class="font-semibold text-gray-800" id="modalDate">-</span>
        </div>

        <div id="modalProcRow" class="hidden justify-between items-center py-2 border-b border-gray-100">
          <span class="text-gray-500">প্রসেস সময়</span>
          <span class="font-semibold text-gray-800" id="modalProc">-</span>
        </div>

        <div class="flex justify-between items-center py-2">
          <span class="text-gray-500">রেফারেন্স ID</span>
          <button type="button" onclick="copyRefId()" class="font-mono text-[11px] bg-gray-100 hover:bg-orange-50 px-2.5 py-1 rounded-lg text-gray-700 font-semibold" id="modalRefBtn">
            -
          </button>
        </div>
      </div>

      <button type="button" onclick="closeDetailModal()" class="w-full py-3 rounded-2xl bg-gray-900 hover:bg-gray-800 text-white font-bold text-sm transition">
        বন্ধ করুন
      </button>
    </div>
  </div>
</div>
{% endblock %}

{% block scripts %}
<script>
  let currentMasked = '';
  let currentFull = '';
  let isUnmasked = false;

  function switchTab(tab) {
    ['tx', 'wd', 'tk'].forEach(t => {
      document.getElementById('tabPanel-' + t).classList.toggle('hidden', t !== tab);
      const btn = document.getElementById('tabBtn-' + t);
      if (t === tab) {
        btn.classList.add('bg-white', 'text-orange-600', 'shadow-xs');
        btn.classList.remove('text-gray-600');
      } else {
        btn.classList.remove('bg-white', 'text-orange-600', 'shadow-xs');
        btn.classList.add('text-gray-600');
      }
    });
  }

  function filterTx(flow, btn) {
    document.querySelectorAll('.tx-filter').forEach(b => {
      b.classList.remove('bg-orange-500', 'text-white');
      b.classList.add('bg-gray-100', 'text-gray-600');
    });
    btn.classList.add('bg-orange-500', 'text-white');
    btn.classList.remove('bg-gray-100', 'text-gray-600');

    document.querySelectorAll('.tx-row').forEach(row => {
      row.style.display = (flow === 'all' || row.dataset.flow === flow) ? 'flex' : 'none';
    });
  }

  function openDetailModal(btn) {
    const d = btn.dataset;
    document.getElementById('modalTitle').innerText = d.title || 'Details';
    document.getElementById('modalAmount').innerText = d.amount || '0.00৳';
    document.getElementById('modalNote').innerText = d.note || '-';
    document.getElementById('modalDate').innerText = d.date || '-';
    document.getElementById('modalRefBtn').innerText = (d.ref || '').slice(0, 14) + '...';
    document.getElementById('modalRefBtn').dataset.fullref = d.ref || '';

    const badge = document.getElementById('modalStatusBadge');
    const numRow = document.getElementById('modalNumberRow');
    const procRow = document.getElementById('modalProcRow');

    if (d.kind === 'withdraw') {
      document.getElementById('modalKindLabel').innerText = 'উইথড্র রসিদ';
      currentMasked = d.masked;
      currentFull = d.fullnum;
      isUnmasked = false;
      document.getElementById('modalNumText').innerText = currentMasked;
      document.getElementById('modalEyeIcon').className = 'fa-solid fa-eye';
      numRow.classList.remove('hidden');
      numRow.classList.add('flex');

      document.getElementById('modalProc').innerText = d.processed || '-';
      procRow.classList.remove('hidden');
      procRow.classList.add('flex');

      const st = (d.status || 'pending').toUpperCase();
      badge.innerText = st;
      badge.className = 'inline-block mt-2 px-3 py-0.5 rounded-full text-[11px] font-bold ' +
        (st === 'APPROVED' ? 'bg-emerald-100 text-emerald-700' :
         st === 'REJECTED' ? 'bg-red-100 text-red-600' : 'bg-amber-100 text-amber-700');
    } else {
      document.getElementById('modalKindLabel').innerText = 'ট্রানজেকশন রসিদ';
      numRow.classList.add('hidden');
      numRow.classList.remove('flex');
      procRow.classList.add('hidden');
      procRow.classList.remove('flex');

      badge.innerText = d.type || 'COMPLETED';
      badge.className = 'inline-block mt-2 px-3 py-0.5 rounded-full text-[11px] font-bold ' +
        (d.positive === 'yes' ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-600');
    }

    const modal = document.getElementById('detailModal');
    modal.classList.remove('hidden');
    modal.classList.add('flex');
  }

  function toggleMaskInModal() {
    isUnmasked = !isUnmasked;
    document.getElementById('modalNumText').innerText = isUnmasked ? currentFull : currentMasked;
    document.getElementById('modalEyeIcon').className = isUnmasked ? 'fa-solid fa-eye-slash' : 'fa-solid fa-eye';
  }

  function copyRefId() {
    const btn = document.getElementById('modalRefBtn');
    navigator.clipboard.writeText(btn.dataset.fullref || '');
    const old = btn.innerText;
    btn.innerText = 'কপি হয়েছে ✓';
    setTimeout(() => btn.innerText = old, 1500);
  }

  function closeDetailModal() {
    const modal = document.getElementById('detailModal');
    modal.classList.add('hidden');
    modal.classList.remove('flex');
  }
</script>
{% endblock %}
