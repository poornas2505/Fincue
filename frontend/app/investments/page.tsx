'use client'

import { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import { formatCurrency } from '@/lib/utils'
import { InstitutionLogo } from '@/components/InstitutionLogo'

export default function InvestmentsPage() {
  const [portfolio, setPortfolio] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [selectedAccount, setSelectedAccount] = useState<any>(null)

  useEffect(() => {
    loadPortfolio()
  }, [])

  // Auto-refresh portfolio every 60 seconds automatically
  useEffect(() => {
    const interval = setInterval(() => {
      loadPortfolio()
    }, 60000) // 60 seconds

    return () => clearInterval(interval)
  }, [])

  const loadPortfolio = async () => {
    try {
      const data = await api.getInvestmentPortfolio()
      setPortfolio(data)
    } catch (error) {
      console.error('Failed to load portfolio:', error)
    } finally {
      setLoading(false)
    }
  }


  const selectAccount = (account: any) => {
    setSelectedAccount(account)
  }

  const closeSidebar = () => {
    setSelectedAccount(null)
  }

  const downloadCSV = () => {
    api.downloadExport('holdings').catch((err) => alert(`Export failed: ${err.message}`))
  }




  if (loading) {
    return <div>Loading...</div>
  }

  if (!portfolio || !portfolio.accounts || portfolio.accounts.length === 0) {
  return (
    <div>
      <div className="sticky top-28 md:top-16 z-10 -mx-0 flex items-center justify-between border-b border-gray-200 bg-gray-50 pb-4 pt-0 mb-6">
        <h1 className="text-3xl font-bold">Investments</h1>
        </div>
        <div className="card text-center py-12">
          <p className="text-gray-600">No investment accounts found.</p>
        </div>
      </div>
    )
  }

  // Use total balance from account balances (more accurate)
  const totalValue = portfolio.total_balance

  return (
    <div className="flex gap-6">
      {/* Left side - Investment Accounts */}
      <div className="flex-1">
        <div className="sticky top-28 md:top-16 z-10 -mx-0 flex items-center justify-between border-b border-gray-200 bg-gray-50 pb-4 pt-0 mb-6">
          <div>
            <h1 className="text-2xl font-bold md:text-3xl">Investments</h1>
          </div>
          <div className="flex gap-3">
        <button onClick={downloadCSV} className="btn-secondary">
          Export CSV
        </button>
          </div>
      </div>

      <div className="card mb-6">
          <div className="flex items-center justify-between">
            <div>
        <h2 className="text-sm font-medium text-gray-600 mb-2">Total Portfolio Value</h2>
        <p className="text-3xl font-bold">{formatCurrency(totalValue)}</p>
            </div>
            <div className="text-right">
            </div>
          </div>
      </div>

      <div className="space-y-4">
          {portfolio.accounts.map((account: any) => {
            const holdingsCount = account.holdings.length
            const isSelected = selectedAccount?.account_id === account.account_id
            
          return (
              <div 
                key={account.account_id} 
                className={`flex cursor-pointer flex-col gap-3 rounded-lg p-4 transition-all duration-200 sm:flex-row sm:items-center sm:justify-between ${
                  isSelected 
                    ? 'bg-blue-50 border-2 border-blue-300' 
                    : 'hover:bg-gray-50 border border-gray-200'
                }`}
                onClick={() => selectAccount(account)}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-start gap-3">
                    <InstitutionLogo 
                      institutionLogo={account.institution_logo}
                      institutionId={account.institution_id}
                      institutionName={account.institution_name}
                    />
                    <div className="min-w-0 flex-1">
                      <h3 className="font-semibold break-words">
                        {account.account_name}
                        {account.account_mask && ` (...${account.account_mask})`}
                      </h3>
                      <p className="mt-0.5 text-xs text-gray-500">{account.institution_name}</p>
                      <p className="text-sm text-gray-600">
                        Investment • {holdingsCount} holdings
                      </p>
                      {/* Account Holder Name */}
                      <div className="mt-2 flex items-center gap-2">
                        <span className="text-xs text-gray-500">Holder:</span>
                        <span className="text-xs text-gray-700 font-medium">
                          {account.account_holder_name || 'Not set'}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
                
                <div className="shrink-0 text-left sm:text-right">
                  <p className="text-xl font-bold text-gray-900">
                    {formatCurrency(account.current_balance)}
                  </p>
                  {account.available_balance && (
                    <p className="text-sm text-gray-600">
                      {formatCurrency(account.available_balance)} available
                    </p>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* Right side - Holdings panel */}
      {selectedAccount && (
        <div className="fixed inset-0 z-40 overflow-y-auto bg-gray-50 p-4 md:static md:inset-auto md:z-auto md:w-[32rem] md:flex-shrink-0 md:overflow-visible md:bg-transparent md:p-0">
          <div className="card md:sticky md:top-4">
            {/* Header with Account Info */}
            <div className="mb-6">
              <div className="mb-4 flex items-start justify-between gap-3">
                <div className="flex min-w-0 items-start gap-3">
                  <InstitutionLogo 
                    institutionLogo={selectedAccount.institution_logo}
                    institutionId={selectedAccount.institution_id}
                    institutionName={selectedAccount.institution_name}
                  />
                  <div className="min-w-0 flex-1">
                    <h2 className="break-words text-xl font-bold">
                      {selectedAccount.account_name}
                      {selectedAccount.account_mask && ` (...${selectedAccount.account_mask})`}
                    </h2>
                    <p className="text-xs text-gray-500">{selectedAccount.institution_name}</p>
                    <p className="text-sm text-gray-600">
                      Investment • {selectedAccount.holdings.length} holdings
                    </p>
                    {/* Account Holder Name */}
                    <div className="mt-2 flex items-center gap-2">
                      <span className="text-xs text-gray-500">Holder:</span>
                      <span className="text-xs text-gray-700 font-medium">
                        {selectedAccount.account_holder_name || 'Not set'}
                      </span>
                    </div>
                  </div>
                </div>
                <button 
                  onClick={closeSidebar}
                  className="text-gray-400 hover:text-gray-600 transition-colors"
                >
                  <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>
              
              <div className="bg-gray-50 rounded-lg p-4">
                <div className="flex justify-between items-center mb-2">
                  <span className="text-sm font-medium text-gray-600">Portfolio Value</span>
                  <span className="text-2xl font-bold text-gray-900">
                    {formatCurrency(selectedAccount.current_balance)}
                  </span>
                </div>
                
                {(() => {
                  const totalCostBasis = selectedAccount.holdings.reduce((sum: number, holding: any) => 
                    sum + (holding.cost_basis || 0), 0);
                  const totalValue = selectedAccount.holdings.reduce((sum: number, holding: any) => {
                    // Calculate live value: quantity × live_price
                    if (holding.live_price && holding.quantity) {
                      return sum + (holding.quantity * holding.live_price);
                    }
                    // Fallback to stored live_value or Plaid value
                    return sum + (holding.live_value || holding.value || 0);
                  }, 0);
                  const totalGainLoss = totalValue - totalCostBasis;
                  const totalGainLossPercent = totalCostBasis > 0 ? (totalGainLoss / totalCostBasis) * 100 : 0;
                  const isGain = totalGainLoss >= 0;
                  
                  if (totalCostBasis > 0) {
                    return (
                      <div className="mt-3 pt-3 border-t border-gray-200">
                        <div className="flex justify-between items-center">
                          <span className="text-sm font-medium text-gray-600">Total Gain/Loss</span>
                          <div className="text-right">
                            <p className={`font-bold ${isGain ? 'text-green-600' : 'text-red-600'}`}>
                              {isGain ? '+' : ''}{formatCurrency(totalGainLoss)}
                            </p>
                            <p className={`text-xs ${isGain ? 'text-green-600' : 'text-red-600'}`}>
                              {isGain ? '+' : ''}{totalGainLossPercent.toFixed(2)}%
                            </p>
                          </div>
                        </div>
                      </div>
                    );
                  }
                  return null;
                })()}
                {selectedAccount.available_balance && (
                  <div className="flex justify-between items-center">
                    <span className="text-xs text-gray-500">Available Cash</span>
                    <span className="text-sm font-semibold text-gray-700">
                      {formatCurrency(selectedAccount.available_balance)}
                    </span>
                  </div>
                )}
                <div className="mt-2 pt-2 border-t border-gray-200">
                  <p className="text-xs text-gray-500">
                    {selectedAccount.institution_name} • {selectedAccount.account_mask}
                  </p>
                  <p className="text-xs text-gray-500">
                    Updated: {new Date(selectedAccount.last_updated).toLocaleDateString()}
                  </p>
                </div>
              </div>
            </div>
            
            {/* Holdings Section */}
            <div>
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-semibold">Holdings</h3>
                <span className="bg-blue-100 text-blue-800 text-xs font-medium px-2 py-1 rounded-full">
                  {selectedAccount.holdings.length} positions
                </span>
              </div>
              
              {selectedAccount.holdings.length > 0 ? (
                <div className="space-y-2 max-h-[calc(100vh-300px)] overflow-y-auto">
                  {selectedAccount.holdings.map((holding: any, index: number) => (
                    <div key={index} className="bg-white border border-gray-200 rounded-lg p-3 hover:shadow-sm transition-shadow">
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <div className="w-1.5 h-1.5 bg-blue-500 rounded-full"></div>
                          <h4 className="font-bold text-base">{holding.symbol}</h4>
                          <span className="text-sm text-gray-500">({holding.quantity.toFixed(2)})</span>
                        </div>
                        <div className="text-right">
                          <span className="text-base font-bold text-gray-900">
                            {(() => {
                              // For crypto symbols, always use Plaid prices
                              const cryptoSymbols = ['BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
                                                   'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'];
                              const isCrypto = cryptoSymbols.includes(holding.symbol);
                              
                              if (isCrypto) {
                                // Always use Plaid value for crypto
                                return formatCurrency(holding.value);
                              }
                              
                              // For stocks, use live price if available
                              if (holding.live_price && holding.quantity) {
                                const liveValue = holding.quantity * holding.live_price;
                                return formatCurrency(liveValue);
                              }
                              // Fallback to stored live_value or Plaid value
                              return formatCurrency(holding.live_value || holding.value);
                            })()}
                          </span>
                          {(() => {
                            const cryptoSymbols = ['BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
                                                 'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'];
                            const isCrypto = cryptoSymbols.includes(holding.symbol);
                            
                            if (isCrypto) {
                              return <div className="text-xs text-gray-500">Plaid</div>;
                            } else if (holding.live_price) {
                              return <div className="text-xs text-blue-600">Live</div>;
                            }
                            return null;
                          })()}
                        </div>
                      </div>
                      
                      <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3 sm:gap-4">
                        <div className="flex flex-col">
                          <span className="text-gray-500 mb-1">Price</span>
                          <p className="font-medium text-sm">
                            {(() => {
                              const cryptoSymbols = ['BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
                                                   'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'];
                              const isCrypto = cryptoSymbols.includes(holding.symbol);
                              
                              if (isCrypto) {
                                // Always use Plaid price for crypto
                                return formatCurrency(holding.price);
                              }
                              // For stocks, use live price if available
                              return holding.live_price ? formatCurrency(holding.live_price) : formatCurrency(holding.price);
                            })()}
                          </p>
                        </div>
                        <div className="flex flex-col">
                          <span className="text-gray-500 mb-1">Change</span>
                          {(() => {
                            const cryptoSymbols = ['BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
                                                 'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'];
                            const isCrypto = cryptoSymbols.includes(holding.symbol);
                            
                            if (isCrypto) {
                              // No live change data for crypto
                              return <p className="text-gray-400 text-sm">-</p>;
                            } else if (holding.live_price && holding.live_change !== undefined) {
                              return (
                                <p className={`font-medium text-sm ${holding.live_change >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                                  {holding.live_change >= 0 ? '+' : ''}{formatCurrency(holding.live_change)}
                                </p>
                              );
                            } else {
                              return <p className="text-gray-400 text-sm">-</p>;
                            }
                          })()}
                        </div>
                        <div className="flex flex-col">
                          <span className="text-gray-500 mb-1">%</span>
                          {(() => {
                            const cryptoSymbols = ['BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
                                                 'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'];
                            const isCrypto = cryptoSymbols.includes(holding.symbol);
                            
                            if (isCrypto) {
                              // No live change data for crypto
                              return <p className="text-gray-400 text-sm">-</p>;
                            } else if (holding.live_price && holding.live_change_percent !== undefined) {
                              return (
                                <p className={`font-medium text-sm ${holding.live_change_percent >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                                  {holding.live_change_percent >= 0 ? '+' : ''}{holding.live_change_percent.toFixed(2)}%
                                </p>
                              );
                            } else {
                              return <p className="text-gray-400 text-sm">-</p>;
                            }
                          })()}
                        </div>
                      </div>
                      
                      {holding.cost_basis && (
                        <div className="mt-2 p-2 bg-gray-50 rounded">
                          <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3 sm:gap-4">
                            <div className="flex flex-col">
                              <span className="text-gray-500 mb-1">Avg Cost</span>
                              <p className="font-medium text-sm">{formatCurrency(holding.cost_basis / holding.quantity)}</p>
                            </div>
                            <div className="flex flex-col">
                              <span className="text-gray-500 mb-1">Gain/Loss</span>
                              {(() => {
                                const cryptoSymbols = ['BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
                                                     'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'];
                                const isCrypto = cryptoSymbols.includes(holding.symbol);
                                
                                // Calculate current value
                                let currentValue;
                                if (isCrypto) {
                                  // For crypto, always use Plaid value
                                  currentValue = holding.value;
                                } else if (holding.live_price && holding.quantity) {
                                  // For stocks, use live price if available
                                  currentValue = holding.quantity * holding.live_price;
                                } else {
                                  currentValue = holding.live_value || holding.value;
                                }
                                
                                const gainLoss = currentValue - holding.cost_basis;
                                const isGain = gainLoss >= 0;
                                return (
                                  <p className={`font-medium text-sm ${isGain ? 'text-green-600' : 'text-red-600'}`}>
                                    {isGain ? '+' : ''}{formatCurrency(gainLoss)}
                                  </p>
                                );
                              })()}
                            </div>
                            <div className="flex flex-col">
                              <span className="text-gray-500 mb-1">%</span>
                              {(() => {
                                const cryptoSymbols = ['BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
                                                     'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'];
                                const isCrypto = cryptoSymbols.includes(holding.symbol);
                                
                                // Calculate current value
                                let currentValue;
                                if (isCrypto) {
                                  // For crypto, always use Plaid value
                                  currentValue = holding.value;
                                } else if (holding.live_price && holding.quantity) {
                                  // For stocks, use live price if available
                                  currentValue = holding.quantity * holding.live_price;
                                } else {
                                  currentValue = holding.live_value || holding.value;
                                }
                                
                                const gainLoss = currentValue - holding.cost_basis;
                                const gainLossPercent = (gainLoss / holding.cost_basis) * 100;
                                const isGain = gainLoss >= 0;
                                return (
                                  <p className={`font-medium text-sm ${isGain ? 'text-green-600' : 'text-red-600'}`}>
                                    {isGain ? '+' : ''}{gainLossPercent.toFixed(1)}%
                                  </p>
                                );
                              })()}
                            </div>
                          </div>
                        </div>
                      )}
                      
                      <div className="mt-1 pt-1 border-t border-gray-100">
                        <div className="flex items-center justify-between text-xs text-gray-500">
                          <span>{holding.asset_class || 'Unknown'}</span>
                          <span>Updated: {new Date(holding.as_of).toLocaleDateString()}</span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12">
                  <div className="w-16 h-16 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-4">
                    <svg className="w-8 h-8 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4" />
                    </svg>
                  </div>
                  <p className="text-gray-500 font-medium">No holdings found</p>
                  <p className="text-sm text-gray-400 mt-1">This account doesn't have any investment positions</p>
          </div>
        )}
      </div>
          </div>
        </div>
      )}
    </div>
  )
}

