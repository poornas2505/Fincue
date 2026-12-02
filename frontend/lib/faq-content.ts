/**
 * FAQ content by page/section. Add or edit Q&A here to show in the Support panel.
 * Key: pathname (e.g. '/', '/accounts') or 'general' for all pages.
 */
export type FaqItem = { question: string; answer: string }

export const faqByPage: Record<string, FaqItem[]> = {
  general: [
    {
      question: 'How do I connect my bank account?',
      answer: 'Go to Accounts and use the "Link account" option. You\'ll be guided through a secure connection with our provider.',
    },
    {
      question: 'Is my financial data secure?',
      answer: 'Yes. We use bank-level security and never store your banking credentials. Account data is encrypted.',
    },
    {
      question: 'How can I get more help?',
      answer: 'You can reach us from Settings or email support@beewise.app with questions.',
    },
  ],
  '/': [
    {
      question: 'What does the overview show?',
      answer: 'The overview summarizes your accounts, recent cash flow, and key balances so you can see your financial picture at a glance.',
    },
    {
      question: 'Why don’t I see all my accounts?',
      answer: 'Only linked accounts appear. Link additional accounts from the Accounts page.',
    },
  ],
  '/accounts': [
    {
      question: 'How do I add an account?',
      answer: 'Click "Link account" and follow the steps to connect your bank or institution securely.',
    },
    {
      question: 'Can I unlink an account?',
      answer: 'Yes. From Accounts you can disconnect an account. Your historical data for that account may be retained according to our data policy.',
    },
  ],
  '/activity': [
    {
      question: 'What transactions are shown?',
      answer: 'Activity shows posted and pending transactions from your linked accounts. Use filters to narrow by date, category, or search.',
    },
    {
      question: 'How do I categorize a transaction?',
      answer: 'Transactions are categorized automatically. You can change categories in transaction details where available.',
    },
  ],
  '/insights': [
    {
      question: 'How are subscriptions detected?',
      answer: 'We look for recurring charges from the same merchant with similar amounts and regular intervals (e.g. weekly, monthly). Only recent renewals are shown.',
    },
    {
      question: 'What does "Next: ~date" mean?',
      answer: 'It’s an approximate next charge date based on past pattern. Dates can shift due to weekends or billing cycles.',
    },
    {
      question: 'Why is a subscription missing or removed?',
      answer: 'Subscriptions are recalculated each time. If there’s no recent charge within the expected interval (with a grace period), it’s removed until we see new activity.',
    },
  ],
  '/investments': [
    {
      question: 'Where does investment data come from?',
      answer: 'Holdings and performance come from your linked investment or brokerage accounts.',
    },
  ],
  '/properties': [
    {
      question: 'How do I add a property?',
      answer: 'Add or link properties from this page. You can track value and details for each property.',
    },
  ],
  '/profile': [
    {
      question: 'What can I update in my profile?',
      answer: 'You can update your name, contact details, and preferences. Account security and password are managed in Settings.',
    },
  ],
  '/settings': [
    {
      question: 'How do I change my password?',
      answer: 'Use the security or account section in Settings to update your password or email.',
    },
    {
      question: 'How do I manage collaborators?',
      answer: 'If your plan supports it, invite or remove collaborators from the Settings or Collaborators section.',
    },
  ],
}

export function getFaqForPath(pathname: string): FaqItem[] {
  const pathFaq = faqByPage[pathname] || []
  const general = faqByPage.general || []
  // Current page FAQs first, then general
  return [...pathFaq, ...general]
}
