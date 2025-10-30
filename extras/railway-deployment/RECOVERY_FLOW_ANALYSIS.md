# PostgreSQL HA Cluster - Recovery Flow Analysis

## 🔄 KỊCH BẢN: TOÀN BỘ CLUSTER DOWN VÀ RECOVERY

### 📊 TRẠNG THÁI TRƯỚC KHI DOWN

```
Cluster đang chạy bình thường:
├── pg-1 (PRIMARY) ← last_known_primary
├── pg-2 (STANDBY) 
├── pg-3 (STANDBY)
└── pg-4 (STANDBY)

File /var/lib/postgresql/data/last_known_primary:
├── pg-1: chứa "pg-1"
├── pg-2: chứa "pg-1"  
├── pg-3: chứa "pg-1"
└── pg-4: chứa "pg-1"
```

---

## 💥 CLUSTER DOWN (Full Outage)

```
Lý do: Mất điện, server crash, Railway restart tất cả services, etc.

Kết quả:
├── Tất cả 4 nodes STOP
├── PGDATA vẫn còn (persistent volume)
├── File last_known_primary vẫn còn
└── Repmgr metadata vẫn còn trong PGDATA
```

---

## 🚀 RECOVERY FLOW (Tất cả nodes restart)

### PHASE 1: Initial Check (All Nodes)

```bash
# Tất cả 4 nodes đều chạy đoạn này:

if ! pgdata_has_db; then
  # Fresh init path → KHÔNG VÀO ĐÂY vì PGDATA có sẵn
else
  # Node has previous data → VÀO ĐÂY ✓
  current_primary=$(find_new_primary || true)
```

**Kết quả Phase 1:**
```
t=0s: Tất cả 4 nodes check find_new_primary()
      ├── pg-1: find_new_primary() → NULL (chưa có ai PRIMARY)
      ├── pg-2: find_new_primary() → NULL
      ├── pg-3: find_new_primary() → NULL
      └── pg-4: find_new_primary() → NULL

→ Tất cả đều vào "No reachable primary" branch
```

---

### PHASE 2: last_known_primary Logic

#### **Node pg-1 (Last Known Primary):**

```bash
# Line 464-492
lk_primary="$(read_last_primary)"  # → "pg-1"

if [ "$NODE_NAME" = "$lk_primary" ]; then  # pg-1 == pg-1 → TRUE ✓
  log "This node is the last-known-primary → will bootstrap as primary"
  
  # Đợi 15 phút (180 rounds × 5s) để check có node nào khác lên PRIMARY không
  for i in $(seq 1 "$RETRY_ROUNDS"); do
    sleep "$RETRY_INTERVAL"
    current_primary=$(find_new_primary || true)
    [ -n "$current_primary" ] && break
  done
  
  # Sau 15 phút vẫn không có primary → Bootstrap chính nó
  if [ -z "$current_primary" ]; then
    gosu postgres pg_ctl -D "$PGDATA" -w start  # Start từ data cũ
    gosu postgres repmgr -f "$REPMGR_CONF" primary register --force
    write_last_primary "$NODE_NAME"
    log "Bootstrapped this node as primary (last-known-primary)."
  fi
fi
```

**Timeline pg-1:**
```
t=0s:   Read last_known_primary → "pg-1"
t=0s:   NODE_NAME == last_known_primary → TRUE
t=0-900s: Đợi 15 phút để check có primary nào khác không
t=900s: Không có → START PostgreSQL từ PGDATA cũ
t=910s: Register làm PRIMARY
t=910s: pg-1 → PRIMARY ✓
```

---

#### **Node pg-2, pg-3, pg-4 (Standby Nodes):**

```bash
# Line 493-535
else
  # This node is NOT last-known-primary
  log "This node is not last-known-primary; will wait until '$lk_primary' becomes primary"
  
  for i in $(seq 1 "$RETRY_ROUNDS"); do  # 15 phút
    sleep "$RETRY_INTERVAL"
    
    # Ưu tiên check last-known-primary host trước
    if wait_for_port "$lk_primary" 5432 3 && is_primary "$lk_primary" 5432; then
      current_primary="${lk_primary}:5432"
      log "Last-known-primary is now up as primary: $current_primary"
      break
    fi
    
    # Không thấy → Thử tìm primary khác
    current_primary=$(find_new_primary || true)
    [ -n "$current_primary" ] && break
  done
  
  # Tìm thấy primary → Rejoin
  if [ -n "$current_primary" ]; then
    if attempt_rewind "$current_primary"; then
      gosu postgres repmgr node rejoin --force --force-rewind
    else
      clone_standby "$current_primary"
    fi
  fi
fi
```

**Timeline pg-2, pg-3, pg-4:**
```
t=0s:   Read last_known_primary → "pg-1"
t=0s:   NODE_NAME != last_known_primary → FALSE
t=0s:   Bắt đầu đợi pg-1 lên PRIMARY
t=5s:   Check pg-1:5432 → Chưa up
t=10s:  Check pg-1:5432 → Chưa up
t=15s:  Check pg-1:5432 → Chưa up
...
t=910s: Check pg-1:5432 → UP và là PRIMARY! ✓
t=910s: attempt_rewind(pg-1)
t=920s: repmgr node rejoin
t=930s: pg-2, pg-3, pg-4 → STANDBY ✓
```

---

### PHASE 3: Fallback to PRIMARY_HINT (Nếu không có last_known_primary)

```bash
# Line 537-575
else
  # No last-known-primary recorded; fall back to PRIMARY_HINT
  log "No last-known-primary recorded; falling back to PRIMARY_HINT='${PRIMARY_HINT}'"
  hint_host=${PRIMARY_HINT%:*}  # → "pg-1"
  
  for i in $(seq 1 "$RETRY_ROUNDS"); do
    sleep "$RETRY_INTERVAL"
    if wait_for_port "$hint_host" 5432 3 && is_primary "$hint_host" 5432; then
      current_primary="${hint_host}:5432"
      break
    fi
    current_primary=$(find_new_primary || true)
    [ -n "$current_primary" ] && break
  done
  
  if [ -n "$current_primary" ]; then
    attempt_rewind "$current_primary"
    repmgr node rejoin --force
  else
    # Infinite loop đợi primary
    while true; do
      sleep "$RETRY_INTERVAL"
      current_primary=$(find_new_primary || true)
      if [ -n "$current_primary" ]; then
        attempt_rewind "$current_primary"
        break
      fi
    done
  fi
fi
```

**Khi nào dùng PRIMARY_HINT?**
- File `last_known_primary` bị mất/corrupt
- Hoặc chưa bao giờ có (lần deploy đầu tiên)

---

## 📊 SO SÁNH 2 SCENARIOS

### Scenario A: Có last_known_primary (Normal Case)

```
Recovery Flow:
t=0s:   All nodes start
t=0s:   All nodes read last_known_primary → "pg-1"
t=0s:   pg-1: "I am last-known-primary, will bootstrap"
t=0s:   pg-2/3/4: "Wait for pg-1 to become primary"
t=900s: pg-1: Start PostgreSQL, register as PRIMARY
t=910s: pg-2/3/4: Detect pg-1 is PRIMARY, rejoin
t=930s: Cluster ONLINE ✓

Primary selection: DETERMINISTIC (theo last_known_primary)
Role: PRIMARY_HINT = FALLBACK (backup plan)
```

---

### Scenario B: KHÔNG có last_known_primary (First Boot hoặc File Lost)

```
Recovery Flow:
t=0s:   All nodes start
t=0s:   All nodes: No last_known_primary file
t=0s:   All nodes: Fallback to PRIMARY_HINT="pg-1"
t=0s:   pg-1: NODE_NAME == PRIMARY_HINT → Init/bootstrap
t=0s:   pg-2/3/4: NODE_NAME != PRIMARY_HINT → Wait
t=30s:  pg-1: Start PostgreSQL, register as PRIMARY
t=40s:  pg-2/3/4: Detect pg-1 is PRIMARY, rejoin
t=60s:  Cluster ONLINE ✓

Primary selection: DETERMINISTIC (theo PRIMARY_HINT)
Role: PRIMARY_HINT = PRIMARY (main plan)
```

---

## 🎯 PRIORITY LOGIC

```
1. find_new_primary() → Tìm PRIMARY đang chạy
   ├─ Có → Rejoin ngay
   └─ Không → Tiếp tục

2. read_last_primary() → Đọc file last_known_primary
   ├─ Có và NODE_NAME khớp → Bootstrap làm PRIMARY
   ├─ Có nhưng NODE_NAME không khớp → Đợi node đó lên PRIMARY
   └─ Không có → Tiếp tục

3. PRIMARY_HINT → Fallback cuối cùng
   ├─ NODE_NAME khớp → Bootstrap làm PRIMARY
   └─ NODE_NAME không khớp → Đợi vô hạn
```

---

## ⚠️ EDGE CASES

### Case 1: last_known_primary bị sai

```
Tình huống:
- File last_known_primary của pg-2 ghi "pg-2" (sai, vì pg-1 mới là primary)
- Cluster down, restart

Kết quả:
t=0s:   pg-2 đọc last_known_primary → "pg-2"
t=0s:   pg-2: "I am last-known-primary, will bootstrap"
t=900s: pg-2 lên PRIMARY

t=0s:   pg-1 đọc last_known_primary → "pg-1"  
t=0s:   pg-1: "I am last-known-primary, will bootstrap"
t=900s: pg-1 lên PRIMARY

→ SPLIT-BRAIN! ⚠️

Giải pháp: Code có wait 15 phút trước khi bootstrap
→ Nếu có 2 nodes cùng nghĩ mình là last-known-primary
→ Node nào start trước sẽ lên PRIMARY trước
→ Node còn lại sẽ detect có primary rồi → Rejoin
```

### Case 2: PRIMARY_HINT trỏ sai node

```
Tình huống:
- PRIMARY_HINT=pg-2
- Nhưng pg-1 mới là node có data mới nhất

Kết quả:
t=0s:   pg-2 khớp PRIMARY_HINT → Bootstrap
t=900s: pg-2 lên PRIMARY (có thể data cũ)
t=910s: pg-1 rejoin vào pg-2 → MẤT DATA! ⚠️

Giải pháp: LUÔN SET PRIMARY_HINT = NODE ban đầu làm PRIMARY
```

---

## ✅ BEST PRACTICES

### 1. Luôn dùng last_known_primary (Automatic)

```bash
# Code tự động ghi file này mỗi khi detect primary
write_last_primary "${current_primary%:*}"

# File: /var/lib/postgresql/data/last_known_primary
# Content: pg-1
```

### 2. PRIMARY_HINT làm fallback

```bash
# Set rõ ràng trong env
PRIMARY_HINT=pg-1

# Hoặc dùng default
: "${PRIMARY_HINT:=pg-1}"
```

### 3. Persistent volumes (Railway)

```
⚠️ CRITICAL: Attach volume để giữ:
- PGDATA
- last_known_primary file
- Repmgr metadata
```

---

## 🔍 KẾT LUẬN

### PRIMARY_HINT vai trò gì khi cluster down?

**1. Normal Recovery (có last_known_primary):**
```
PRIMARY_HINT → KHÔNG DÙNG
last_known_primary → DÙNG
```

**2. Full Outage Recovery (mất last_known_primary):**
```
PRIMARY_HINT → DÙNG (fallback)
```

**3. First Boot:**
```
PRIMARY_HINT → DÙNG (primary plan)
```

### Tóm tắt:

- ✅ **last_known_primary** = Smart recovery (tự động, ưu tiên)
- ✅ **PRIMARY_HINT** = Fallback + Bootstrap hint
- ✅ **Cần cả 2** để đảm bảo cluster luôn recovery được
- ⚠️ **Không có PRIMARY_HINT** = Deadlock nếu mất last_known_primary

### Railway Setup:

```bash
# Recommended:
NODE_NAME=pg-1
PRIMARY_HINT=pg-1  # Explicit, clear

# Minimal (dùng default):
NODE_NAME=pg-1
# PRIMARY_HINT tự động = pg-1 (từ default)
```

**Timeline thực tế Railway full restart:**
```
0:00  - Railway restart all services
0:01  - pg-1 reads last_known_primary → "pg-1"
0:01  - pg-2/3/4 reads last_known_primary → "pg-1"
0:01  - pg-1 starts waiting 15min before bootstrap
0:01  - pg-2/3/4 wait for pg-1 to become primary
15:00 - pg-1 bootstraps as primary (no other primary found)
15:10 - pg-2/3/4 detect pg-1 is primary → rejoin
15:30 - Cluster fully operational ✓
```

**Với PRIMARY_HINT đúng, worst case recovery: ~15-20 phút**
