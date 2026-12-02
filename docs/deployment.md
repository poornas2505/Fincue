# Deployment Guide

This document outlines what you need to deploy BeeWise to production.

## Overview

BeeWise consists of multiple components that need to be deployed:

1. **Backend API** (FastAPI)
2. **Consumer Frontend** (Next.js)
3. **Admin Frontend** (Next.js)
4. **PostgreSQL Database**
5. **Celery Worker** (background tasks)
6. **Celery Beat** (scheduled tasks)

## Deployment Options

### Option 1: Docker Compose (Simplest for VPS/Dedicated Server)

If you have a VPS or dedicated server, you can use Docker Compose:

```bash
# 1. Clone repository
git clone <your-repo-url>
cd beewise

# 2. Configure environment variables
cp backend/.env.example backend/.env
# Edit backend/.env with production values

# 3. Update frontend API URL
# Edit frontend/.env.local:
NEXT_PUBLIC_API_URL=https://api.yourdomain.com

# 4. Update admin-frontend API URL
# Edit admin-frontend/.env.local:
NEXT_PUBLIC_API_URL=https://api.yourdomain.com

# 5. Build and run
docker-compose up -d
```

**Requirements:**
- VPS/Server with Docker and Docker Compose installed
- Domain name pointing to your server IP
- SSL certificate (Let's Encrypt recommended)

### Option 2: Separate Services (Recommended for Scalability)

Deploy each component separately for better scalability and reliability.

#### Backend (FastAPI)

**Recommended platforms:**
- **Railway** (easiest)
- **Render**
- **Fly.io**
- **AWS ECS/EC2**
- **DigitalOcean App Platform**

**Required environment variables:**
```bash
# Database
DATABASE_URL=postgresql://user:password@host:5432/beewise

# JWT Secret
JWT_SECRET=your-secure-random-secret-key

# Encryption Master Key
ENCRYPTION_KEY=your-32-byte-base64-encoded-key

# Plaid Configuration
PLAID_CLIENT_ID=your-plaid-client-id
PLAID_SECRET=your-plaid-secret-key
PLAID_ENV=production
PLAID_REDIRECT_URI=https://yourdomain.com/oauth-callback

# Celery (Redis/RabbitMQ)
CELERY_BROKER_URL=redis://redis-host:6379/0
CELERY_RESULT_BACKEND=redis://redis-host:6379/0

# Optional
OPENAI_API_KEY=your-openai-api-key  # For AI categorization
ZILLOW_API_KEY=your-zillow-api-key  # For property data
```

#### PostgreSQL Database

**Recommended platforms:**
- **Supabase** (free tier available)
- **Railway**
- **AWS RDS**
- **DigitalOcean Managed Databases**
- **Neon** (serverless PostgreSQL)

#### Redis (for Celery)

**Recommended platforms:**
- **Upstash** (serverless Redis)
- **Railway**
- **Redis Cloud**
- **AWS ElastiCache**

#### Consumer Frontend (Next.js)

**Recommended platforms:**
- **Vercel** (easiest for Next.js, free tier)
- **Netlify**
- **Railway**
- **Render**

**Required environment variable:**
```bash
NEXT_PUBLIC_API_URL=https://api.yourdomain.com
```

**Build command:**
```bash
npm run build
```

**Start command:**
```bash
npm start
```

#### Admin Frontend (Next.js)

Same as Consumer Frontend, but separate deployment.

**Required environment variable:**
```bash
NEXT_PUBLIC_API_URL=https://api.yourdomain.com
```

#### Celery Worker & Beat

**Recommended platforms:**
- Same server as backend (simplest)
- **Railway** (can run multiple processes)
- **Render** (background workers)
- **AWS ECS** (Fargate)

**Note:** Worker and Beat need access to:
- Same database as backend
- Same Redis broker
- Same environment variables as backend

## Production Checklist

### Security

- [ ] Change all default secrets (JWT_SECRET, ENCRYPTION_KEY)
- [ ] Use strong, randomly generated secrets (32+ characters)
- [ ] Enable HTTPS/SSL for all services
- [ ] Set secure CORS origins in backend
- [ ] Review and restrict database access
- [ ] Enable database backups
- [ ] Use environment variables (never commit secrets)
- [ ] Review Plaid webhook security

### Environment Configuration

- [ ] Set `PLAID_ENV=production`
- [ ] Configure production Plaid credentials
- [ ] Set production database URL
- [ ] Configure Redis/Celery broker
- [ ] Set frontend API URLs correctly
- [ ] Set `FRONTEND_URL` to the address users open, and list any other app address in `ALLOWED_ORIGINS` (the API only answers browsers from named origins)
- [ ] Keep `DEBUG=false`
- [ ] Run without the development servers: `BEEWISE_PROD=1 ./start.sh`, or `uvicorn` without `--reload` and `next build && next start`
- [ ] Configure Plaid redirect URI for production domain
- [ ] Add production domain to Plaid dashboard

### Database

- [ ] Run database migrations: `alembic upgrade head`
- [ ] Set up automated backups
- [ ] Configure connection pooling
- [ ] Monitor database performance

### Monitoring & Logging

- [ ] Set up error tracking (Sentry, Rollbar, etc.)
- [ ] Configure logging aggregation
- [ ] Set up uptime monitoring
- [ ] Monitor Celery worker health
- [ ] Set up alerts for critical errors

### Scaling Considerations

- [ ] Backend: Consider load balancing for high traffic
- [ ] Database: Use connection pooling
- [ ] Worker: Scale workers based on queue length
- [ ] Frontend: Use CDN for static assets (auto with Vercel/Netlify)

## Quick Start: Railway Deployment (Easiest)

Railway can deploy most components easily:

1. **Create Railway account** and connect GitHub repo
2. **Add PostgreSQL service** (Railway will provide DATABASE_URL)
3. **Add Redis service** (Railway will provide REDIS_URL)
4. **Deploy Backend:**
   - New service from GitHub
   - Root directory: `backend`
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Add all environment variables
5. **Deploy Consumer Frontend:**
   - New service from GitHub
   - Root directory: `frontend`
   - Build command: `npm install && npm run build`
   - Start command: `npm start`
   - Add NEXT_PUBLIC_API_URL
6. **Deploy Admin Frontend:**
   - Same as Consumer Frontend but root directory: `admin-frontend`
7. **Deploy Celery Worker:**
   - New service from GitHub
   - Root directory: `backend`
   - Start command: `celery -A app.worker worker --loglevel=info`
   - Same environment variables as backend
8. **Deploy Celery Beat:**
   - New service from GitHub
   - Root directory: `backend`
   - Start command: `celery -A app.worker beat --loglevel=info`
   - Same environment variables as backend

## Domain & DNS Setup

1. **Purchase domain** (if you don't have one)
2. **Point DNS records:**
   - `api.yourdomain.com` → Backend service
   - `app.yourdomain.com` → Consumer Frontend
   - `admin.yourdomain.com` → Admin Frontend
3. **SSL certificates:** Most platforms (Railway, Vercel, Netlify) auto-configure SSL

## Post-Deployment

1. **Create admin user** (first user in database gets admin privileges, or modify directly in DB)
2. **Test Plaid Link flow** end-to-end
3. **Verify webhooks** are receiving from Plaid
4. **Test Celery worker** by triggering a sync
5. **Monitor logs** for errors
6. **Set up backups** for database

## Common Issues

### CORS Errors
- Ensure backend CORS origins include your frontend domains
- Check `allowed_origins` in backend config

### Database Connection Errors
- Verify DATABASE_URL is correct
- Check database allows connections from your backend IP
- Ensure database is accessible (not blocked by firewall)

### Celery Worker Not Processing Tasks
- Verify Redis/Celery broker URL is correct
- Check worker logs for errors
- Ensure worker has same environment variables as backend

### Plaid Webhook Errors
- Verify webhook URL is accessible from internet
- Check webhook URL in Plaid dashboard matches your backend
- Ensure backend can receive POST requests at webhook endpoint

## Support

For deployment-specific issues, check:
- Platform-specific documentation (Railway, Vercel, etc.)
- Backend logs for error messages
- Celery worker logs
- Database connection logs

