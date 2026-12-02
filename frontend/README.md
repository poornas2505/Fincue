# BeeWise Frontend

Next.js frontend for BeeWise personal finance application.

## Setup

1. Install dependencies:
```bash
npm install
```

2. Create `.env.local`:
```
NEXT_PUBLIC_API_URL=http://localhost:8000
```

3. Run development server:
```bash
npm run dev
```

4. Open http://localhost:3000

## Features

- **Overview**: Dashboard with cashflow, totals, and runway
- **Accounts**: View all connected accounts
- **Activity**: Transaction feed with search/filters
- **Investments**: Portfolio holdings
- **Settings**: Manage connections and export data

## Tech Stack

- Next.js 14 (App Router)
- TypeScript
- Tailwind CSS
- react-plaid-link

