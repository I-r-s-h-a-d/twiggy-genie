-- Twiggy Genie Database Schema (PostgreSQL 13+ / Neon / Supabase compatible)

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    diet TEXT NOT NULL CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens TEXT[] NOT NULL DEFAULT '{}',
    city TEXT NOT NULL,
    address TEXT NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    default_budget INT NOT NULL DEFAULT 500 CHECK (default_budget > 0),
    is_eval BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    cuisine TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    rating DOUBLE PRECISION NOT NULL,
    open_hours TEXT NOT NULL,
    is_open BOOLEAN NOT NULL DEFAULT TRUE,
    price_band INT NOT NULL CHECK (price_band BETWEEN 1 AND 5)
);

CREATE TABLE IF NOT EXISTS dishes (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    veg_type TEXT NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly BOOLEAN NOT NULL DEFAULT FALSE,
    spice_level INT NOT NULL DEFAULT 1,
    allergens TEXT[] NOT NULL DEFAULT '{}',
    price INT NOT NULL CHECK (price >= 0),
    prep_minutes INT NOT NULL CHECK (prep_minutes >= 0),
    rating DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS carts (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cart_items (
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id TEXT NOT NULL REFERENCES dishes(id) ON DELETE CASCADE,
    quantity INT NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (user_id, dish_id)
);

CREATE TABLE IF NOT EXISTS confirmations (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cart_hash TEXT NOT NULL,
    total_amount INT NOT NULL,
    requires_high_value_ack BOOLEAN NOT NULL DEFAULT FALSE,
    expires_at TIMESTAMPTZ NOT NULL,
    used BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
    items JSONB NOT NULL,
    total_amount INT NOT NULL,
    delivery_address TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')),
    eta_minutes INT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(LOWER(city));
CREATE INDEX IF NOT EXISTS idx_restaurants_cuisine ON restaurants(LOWER(cuisine));
CREATE INDEX IF NOT EXISTS idx_restaurants_is_open ON restaurants(is_open);
CREATE INDEX IF NOT EXISTS idx_dishes_restaurant_id ON dishes(restaurant_id);
CREATE INDEX IF NOT EXISTS idx_dishes_veg_type ON dishes(veg_type);
CREATE INDEX IF NOT EXISTS idx_dishes_price ON dishes(price);
CREATE INDEX IF NOT EXISTS idx_confirmations_user_id ON confirmations(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_user_created ON orders(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
