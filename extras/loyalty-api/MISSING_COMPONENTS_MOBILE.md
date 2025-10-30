# Loyalty System - Missing Components Analysis

## 🎯 Phân tích hiện trạng

### ✅ Đã có (Database & Backend Core)
- Hot/Cold architecture cho performance
- Point earn/burn/refund logic
- Error handling & retry mechanism
- Background reconciliation jobs
- Merchant authentication (JWT)
- Audit trail & reporting

### ❌ THIẾU - Critical cho Mobile App

---

## 📱 1. MOBILE-FACING APIS

### A. Customer/Member APIs (Quan trọng nhất!)

**Hiện tại:** Chỉ có merchant APIs (B2B)
**Thiếu:** Customer/Member APIs (B2C) - Mobile app cần!

```python
# app/routers/member.py (THIẾU!)

# Authentication
POST /api/v1/member/register
POST /api/v1/member/login
POST /api/v1/member/refresh-token
POST /api/v1/member/logout

# Profile
GET /api/v1/member/profile
PUT /api/v1/member/profile
POST /api/v1/member/avatar
PUT /api/v1/member/change-password

# Points (Customer view)
GET /api/v1/member/points/balance          # Số điểm hiện tại
GET /api/v1/member/points/history          # Lịch sử tích/tiêu điểm
GET /api/v1/member/points/expiring         # Điểm sắp hết hạn
GET /api/v1/member/points/earn-rate        # Tỷ lệ quy đổi (1000đ = bao nhiêu điểm)

# Vouchers (Customer view)
GET /api/v1/member/vouchers/available      # Voucher có thể đổi
GET /api/v1/member/vouchers/my-vouchers    # Voucher của tôi
POST /api/v1/member/vouchers/redeem/{code} # Đổi điểm lấy voucher
GET /api/v1/member/vouchers/{id}/detail    # Chi tiết voucher

# Rewards Catalog
GET /api/v1/member/rewards/categories      # Danh mục quà tặng
GET /api/v1/member/rewards/list            # Danh sách quà tặng
GET /api/v1/member/rewards/{id}            # Chi tiết quà tặng
POST /api/v1/member/rewards/{id}/redeem    # Đổi điểm lấy quà

# Tiers/Membership Levels
GET /api/v1/member/tier/current            # Hạng thành viên hiện tại
GET /api/v1/member/tier/benefits           # Quyền lợi theo hạng
GET /api/v1/member/tier/progress           # Tiến độ lên hạng
```

---

## 📊 2. LOYALTY PROGRAM MANAGEMENT

### B. Program/Campaign APIs (Thiếu!)

```python
# app/routers/programs.py (THIẾU!)

# Loyalty Programs
GET /api/v1/programs                       # Danh sách chương trình
GET /api/v1/programs/{id}                  # Chi tiết chương trình
POST /api/v1/member/programs/{id}/join     # Tham gia chương trình
GET /api/v1/member/programs/joined         # Chương trình đã tham gia

# Campaigns (Flash sale, double points, etc)
GET /api/v1/campaigns/active               # Campaign đang chạy
GET /api/v1/campaigns/{id}/detail          # Chi tiết campaign
POST /api/v1/campaigns/{id}/participate    # Tham gia campaign

# Challenges/Missions
GET /api/v1/member/challenges              # Nhiệm vụ (mua 5 đơn, mời bạn, etc)
GET /api/v1/member/challenges/{id}/progress # Tiến độ nhiệm vụ
POST /api/v1/member/challenges/{id}/claim  # Nhận thưởng nhiệm vụ
```

---

## 🎁 3. REWARDS & REDEMPTION

### C. Reward Catalog (Thiếu!)

**Database tables cần thêm:**

```sql
-- reward.categories
CREATE TABLE reward.categories (
    category_id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    icon_url VARCHAR(500),
    display_order INT DEFAULT 0,
    is_active BOOLEAN DEFAULT TRUE
);

-- reward.items
CREATE TABLE reward.items (
    reward_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id),
    category_id INT REFERENCES reward.categories(category_id),
    name VARCHAR(255) NOT NULL,
    description TEXT,
    image_url VARCHAR(500),
    points_required INT NOT NULL,
    stock_quantity INT,
    stock_reserved INT DEFAULT 0,
    valid_from TIMESTAMP,
    valid_until TIMESTAMP,
    terms_conditions TEXT,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

-- reward.redemptions
CREATE TABLE reward.redemptions (
    redemption_id SERIAL PRIMARY KEY,
    customer_id INT REFERENCES customer.customers(customer_id),
    reward_id INT REFERENCES reward.items(reward_id),
    points_spent INT NOT NULL,
    status VARCHAR(20) DEFAULT 'pending', -- pending, approved, shipped, completed, cancelled
    delivery_address JSONB,
    tracking_code VARCHAR(100),
    redeemed_at TIMESTAMP DEFAULT NOW(),
    fulfilled_at TIMESTAMP
);
```

---

## 👥 4. SOCIAL & REFERRAL

### D. Referral Program (Thiếu!)

```sql
-- referral.referrals
CREATE TABLE referral.referrals (
    referral_id SERIAL PRIMARY KEY,
    referrer_customer_id INT REFERENCES customer.customers(customer_id),
    referred_customer_id INT REFERENCES customer.customers(customer_id),
    referral_code VARCHAR(50) UNIQUE NOT NULL,
    status VARCHAR(20) DEFAULT 'pending', -- pending, completed, rewarded
    referrer_reward_points INT,
    referred_reward_points INT,
    created_at TIMESTAMP DEFAULT NOW(),
    completed_at TIMESTAMP
);
```

**APIs:**

```python
# app/routers/referral.py (THIẾU!)

GET /api/v1/member/referral/my-code        # Mã giới thiệu của tôi
GET /api/v1/member/referral/stats          # Thống kê: đã mời bao nhiêu người
POST /api/v1/member/referral/apply/{code}  # Nhập mã giới thiệu
GET /api/v1/member/referral/rewards        # Thưởng từ giới thiệu
```

---

## 🔔 5. NOTIFICATIONS

### E. Push Notifications & Inbox (Thiếu!)

```sql
-- notification.messages
CREATE TABLE notification.messages (
    message_id BIGSERIAL PRIMARY KEY,
    customer_id INT REFERENCES customer.customers(customer_id),
    type VARCHAR(50) NOT NULL, -- points_earned, voucher_expiring, reward_available, tier_upgraded
    title VARCHAR(255) NOT NULL,
    content TEXT,
    image_url VARCHAR(500),
    deep_link VARCHAR(500), -- app://rewards/123
    is_read BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);

-- notification.push_tokens
CREATE TABLE notification.push_tokens (
    token_id SERIAL PRIMARY KEY,
    customer_id INT REFERENCES customer.customers(customer_id),
    device_token VARCHAR(500) NOT NULL,
    device_type VARCHAR(20), -- ios, android
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);
```

**APIs:**

```python
# app/routers/notifications.py (THIẾU!)

GET /api/v1/member/notifications           # Danh sách thông báo
PUT /api/v1/member/notifications/{id}/read # Đánh dấu đã đọc
POST /api/v1/member/notifications/register-token # Đăng ký push token
DELETE /api/v1/member/notifications/unregister-token
```

---

## 🎯 6. MEMBERSHIP TIERS

### F. Tier System (Thiếu!)

```sql
-- membership.tiers
CREATE TABLE membership.tiers (
    tier_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id),
    name VARCHAR(100) NOT NULL, -- Bronze, Silver, Gold, Platinum
    display_order INT DEFAULT 0,
    min_points_lifetime INT NOT NULL, -- Tổng điểm tích lũy cần đạt
    benefits JSONB, -- {"point_multiplier": 1.5, "free_shipping": true, "birthday_bonus": 1000}
    icon_url VARCHAR(500),
    color_hex VARCHAR(7), -- #FFD700 for Gold
    created_at TIMESTAMP DEFAULT NOW()
);

-- membership.customer_tiers
CREATE TABLE membership.customer_tiers (
    customer_id INT PRIMARY KEY REFERENCES customer.customers(customer_id),
    current_tier_id INT REFERENCES membership.tiers(tier_id),
    next_tier_id INT REFERENCES membership.tiers(tier_id),
    points_to_next_tier INT,
    tier_achieved_at TIMESTAMP,
    tier_expires_at TIMESTAMP -- Một số chương trình hạng thành viên hết hạn hàng năm
);
```

---

## 📍 7. STORE LOCATOR & QR CODE

### G. Store Check-in & QR Scan (Thiếu!)

```sql
-- store.locations
CREATE TABLE store.locations (
    store_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id),
    name VARCHAR(255) NOT NULL,
    address TEXT,
    latitude DECIMAL(10, 8),
    longitude DECIMAL(11, 8),
    phone VARCHAR(20),
    opening_hours JSONB,
    is_active BOOLEAN DEFAULT TRUE
);

-- store.check_ins
CREATE TABLE store.check_ins (
    check_in_id BIGSERIAL PRIMARY KEY,
    customer_id INT REFERENCES customer.customers(customer_id),
    store_id INT REFERENCES store.locations(store_id),
    points_earned INT,
    check_in_at TIMESTAMP DEFAULT NOW()
);
```

**APIs:**

```python
# app/routers/stores.py (THIẾU!)

GET /api/v1/stores/nearby?lat={lat}&lng={lng}&radius={km}
GET /api/v1/stores/{id}/detail
POST /api/v1/member/stores/{id}/check-in   # Check-in tại cửa hàng
POST /api/v1/member/qr/scan                # Quét QR code tích điểm
```

---

## 💰 8. GAMIFICATION

### H. Spin Wheel, Lucky Draw (Thiếu!)

```sql
-- gamification.lucky_draws
CREATE TABLE gamification.lucky_draws (
    draw_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id),
    name VARCHAR(255) NOT NULL,
    entry_cost_points INT NOT NULL, -- Tiêu bao nhiêu điểm để quay 1 lần
    prizes JSONB, -- [{"type": "points", "value": 100, "probability": 0.5}, ...]
    max_draws_per_day INT,
    valid_from TIMESTAMP,
    valid_until TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE
);

-- gamification.draw_history
CREATE TABLE gamification.draw_history (
    history_id BIGSERIAL PRIMARY KEY,
    customer_id INT REFERENCES customer.customers(customer_id),
    draw_id INT REFERENCES gamification.lucky_draws(draw_id),
    prize_type VARCHAR(50), -- points, voucher, reward
    prize_value INT,
    drawn_at TIMESTAMP DEFAULT NOW()
);
```

**APIs:**

```python
# app/routers/gamification.py (THIẾU!)

GET /api/v1/member/lucky-draw/available    # Vòng quay may mắn khả dụng
POST /api/v1/member/lucky-draw/{id}/spin   # Quay thử vận may
GET /api/v1/member/lucky-draw/history      # Lịch sử quay
```

---

## 📈 9. ANALYTICS & INSIGHTS

### I. Member Dashboard (Thiếu!)

```python
# app/routers/insights.py (THIẾU!)

GET /api/v1/member/insights/summary        
# Response:
{
    "total_points_earned": 10000,
    "total_points_spent": 3000,
    "rank_percentile": 75, // Top 25% members
    "days_active": 120,
    "favorite_categories": ["Electronics", "Fashion"],
    "next_milestone": {
        "type": "tier_upgrade",
        "points_needed": 500,
        "reward": "Free shipping for 1 year"
    }
}

GET /api/v1/member/insights/spending-chart # Biểu đồ chi tiêu theo tháng
GET /api/v1/member/insights/points-forecast # Dự đoán điểm hết hạn
```

---

## 🔐 10. SECURITY & FRAUD

### J. Transaction Verification (Thiếu!)

```sql
-- security.suspicious_activities
CREATE TABLE security.suspicious_activities (
    activity_id BIGSERIAL PRIMARY KEY,
    customer_id INT REFERENCES customer.customers(customer_id),
    activity_type VARCHAR(50), -- rapid_redemption, multiple_devices, unusual_location
    description TEXT,
    risk_score INT, -- 1-100
    is_blocked BOOLEAN DEFAULT FALSE,
    detected_at TIMESTAMP DEFAULT NOW(),
    resolved_at TIMESTAMP
);

-- security.verification_codes
CREATE TABLE security.verification_codes (
    code_id SERIAL PRIMARY KEY,
    customer_id INT REFERENCES customer.customers(customer_id),
    code VARCHAR(6) NOT NULL,
    purpose VARCHAR(50), -- login, redeem_reward, change_password
    expires_at TIMESTAMP NOT NULL,
    used_at TIMESTAMP
);
```

**APIs:**

```python
# app/routers/security.py (THIẾU!)

POST /api/v1/member/security/send-otp      # Gửi OTP qua SMS/Email
POST /api/v1/member/security/verify-otp    # Xác thực OTP
POST /api/v1/member/security/enable-2fa    # Bật 2FA
```

---

## 📱 11. MOBILE-SPECIFIC FEATURES

### K. App Settings & Preferences (Thiếu!)

```sql
-- app.user_preferences
CREATE TABLE app.user_preferences (
    customer_id INT PRIMARY KEY REFERENCES customer.customers(customer_id),
    language VARCHAR(10) DEFAULT 'vi',
    currency VARCHAR(3) DEFAULT 'VND',
    notifications_enabled BOOLEAN DEFAULT TRUE,
    email_notifications BOOLEAN DEFAULT TRUE,
    sms_notifications BOOLEAN DEFAULT FALSE,
    push_notifications BOOLEAN DEFAULT TRUE,
    theme VARCHAR(20) DEFAULT 'light', -- light, dark, auto
    updated_at TIMESTAMP DEFAULT NOW()
);
```

**APIs:**

```python
# app/routers/settings.py (THIẾU!)

GET /api/v1/member/settings/preferences
PUT /api/v1/member/settings/preferences
GET /api/v1/member/settings/privacy
PUT /api/v1/member/settings/privacy
POST /api/v1/member/settings/delete-account # GDPR compliance
```

---

## 🎨 12. CONTENT MANAGEMENT

### L. Banners, News, Tutorials (Thiếu!)

```sql
-- content.banners
CREATE TABLE content.banners (
    banner_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id),
    title VARCHAR(255),
    image_url VARCHAR(500) NOT NULL,
    link_url VARCHAR(500),
    display_order INT DEFAULT 0,
    valid_from TIMESTAMP,
    valid_until TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE
);

-- content.news_articles
CREATE TABLE content.news_articles (
    article_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id),
    title VARCHAR(255) NOT NULL,
    summary TEXT,
    content TEXT,
    cover_image VARCHAR(500),
    published_at TIMESTAMP DEFAULT NOW(),
    is_published BOOLEAN DEFAULT FALSE
);
```

---

## 📋 TỔNG KẾT: Các components còn thiếu

### 🔴 CRITICAL (Không thể thiếu cho mobile app)

1. ✅ **Member Authentication** (Register, Login, Profile)
2. ✅ **Member Points API** (Balance, History, Expiring)
3. ✅ **Rewards Catalog** (Browse, Detail, Redeem)
4. ✅ **My Vouchers** (Available, Owned, Redeem)
5. ✅ **Notifications** (Inbox, Push tokens)

### 🟡 HIGH PRIORITY (Tăng engagement)

6. ✅ **Referral Program** (Invite friends, earn points)
7. ✅ **Membership Tiers** (Bronze/Silver/Gold, benefits)
8. ✅ **Campaigns** (Double points, flash sales)
9. ✅ **Store Locator** (Find nearest store, check-in)

### 🟢 NICE TO HAVE (Differentiation)

10. ✅ **Gamification** (Lucky draw, spin wheel)
11. ✅ **Challenges/Missions** (Complete tasks for bonus)
12. ✅ **Insights Dashboard** (Spending analytics, forecast)
13. ✅ **Content** (Banners, news, tutorials)
14. ✅ **Social Features** (Leaderboard, share achievements)

---

## 🚀 Recommended Implementation Order

### Phase 1: Core Mobile Features (Week 1-2)
```
1. Member Auth (register/login/profile)
2. Points Balance & History APIs
3. Voucher listing & redemption
4. Basic notifications
```

### Phase 2: Rewards & Engagement (Week 3-4)
```
5. Rewards catalog
6. Redemption flow
7. Tier system
8. Referral program
```

### Phase 3: Advanced Features (Week 5-6)
```
9. Gamification
10. Store check-in
11. Campaigns
12. Push notifications
```

### Phase 4: Analytics & Content (Week 7-8)
```
13. Member insights
14. Content management
15. Security enhancements
16. Admin dashboards
```

---

## 💡 Mobile App Screen Examples

```
Home Screen:
├── Banner carousel
├── Points balance card
├── Quick actions (Scan QR, Rewards, Vouchers)
├── Current tier & progress
├── Active campaigns
└── Recommended rewards

Points Screen:
├── Total balance
├── Points expiring soon
├── Transaction history (earn/burn)
└── Points-to-cash converter

Rewards Screen:
├── Categories filter
├── Reward grid
├── Search bar
└── Cart for redemption

Profile Screen:
├── Avatar & name
├── Tier badge
├── Referral code
├── Settings
└── Logout
```

---

Bạn muốn tôi implement phần nào trước? Tôi suggest bắt đầu với **Phase 1: Core Mobile Features** nhé! 🚀
