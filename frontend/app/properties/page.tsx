"use client"

import { useState, useEffect } from 'react'
import { formatCurrency } from '@/lib/utils'
import { api, getApiUrl } from '@/lib/api'

interface Property {
  id: string
  address: string
  city?: string
  state?: string
  zip_code?: string
  current_value?: number
  zestimate?: number
  rent_estimate?: number
  property_type?: string
  bedrooms?: number
  bathrooms?: number
  square_feet?: number
  lot_size?: number
  year_built?: number
  last_sold_date?: string
  last_sold_price?: number
  mortgage_balance?: number
  mortgage_account_id?: string
  zillow_id?: string
  zillow_url?: string
  last_updated?: string
  created_at: string
}

export default function PropertiesPage() {
  const [properties, setProperties] = useState<Property[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showAddForm, setShowAddForm] = useState(false)
  const [editingProperty, setEditingProperty] = useState<string | null>(null)
  const [newProperty, setNewProperty] = useState({
    address: '',
    city: '',
    state: '',
    zip_code: '',
    mortgage_balance: '',
    mortgage_account_id: ''
  })
  const [accounts, setAccounts] = useState<any[]>([])
  const [mortgageAccounts, setMortgageAccounts] = useState<any[]>([])

  useEffect(() => {
    fetchProperties()
    fetchAccounts()
  }, [])

  const fetchProperties = async () => {
    try {
      const token = api.getToken()
      const response = await fetch(`${getApiUrl()}/properties`, {
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        }
      })

      if (!response.ok) {
        throw new Error('Failed to fetch properties')
      }

      const data = await response.json()
      setProperties(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'An error occurred')
    } finally {
      setLoading(false)
    }
  }

  const fetchAccounts = async () => {
    try {
      const token = api.getToken()
      const response = await fetch(`${getApiUrl()}/accounts`, {
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        }
      })

      if (!response.ok) {
        throw new Error('Failed to fetch accounts')
      }

      const data = await response.json()
      setAccounts(data)
      
      // Filter for mortgage accounts (loan accounts)
      const mortgageAccounts = data.filter((account: any) => 
        account.type === 'loan' || 
        account.subtype === 'mortgage' ||
        account.name.toLowerCase().includes('mortgage') ||
        account.name.toLowerCase().includes('loan')
      )
      setMortgageAccounts(mortgageAccounts)
    } catch (err) {
      console.error('Failed to fetch accounts:', err)
    }
  }

  const addProperty = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      const token = api.getToken()
      const response = await fetch(`${getApiUrl()}/properties`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(newProperty)
      })

      if (!response.ok) {
        throw new Error('Failed to add property')
      }

      const property = await response.json()
      setProperties([...properties, property])
      setNewProperty({ address: '', city: '', state: '', zip_code: '', mortgage_balance: '', mortgage_account_id: '' })
      setShowAddForm(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add property')
    }
  }

  const refreshProperty = async (propertyId: string) => {
    try {
      const token = api.getToken()
      const response = await fetch(`${getApiUrl()}/properties/${propertyId}/refresh`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        }
      })

      if (!response.ok) {
        throw new Error('Failed to refresh property')
      }

      const updatedProperty = await response.json()
      setProperties(properties.map(p => p.id === propertyId ? updatedProperty.property : p))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to refresh property')
    }
  }

  const updateProperty = async (propertyId: string, updateData: any) => {
    try {
      const token = api.getToken()
      const response = await fetch(`${getApiUrl()}/properties/${propertyId}`, {
        method: 'PUT',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(updateData)
      })

      if (!response.ok) {
        throw new Error('Failed to update property')
      }

      const updatedProperty = await response.json()
      setProperties(properties.map(p => p.id === propertyId ? updatedProperty : p))
      setEditingProperty(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update property')
    }
  }

  const deleteProperty = async (propertyId: string) => {
    if (!confirm('Are you sure you want to delete this property?')) return

    try {
      const token = api.getToken()
      const response = await fetch(`${getApiUrl()}/properties/${propertyId}`, {
        method: 'DELETE',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        }
      })

      if (!response.ok) {
        throw new Error('Failed to delete property')
      }

      setProperties(properties.filter(p => p.id !== propertyId))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete property')
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mx-auto"></div>
          <p className="mt-4 text-gray-600">Loading properties...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="flex gap-6">
      {/* Left side - Properties */}
      <div className="flex-1">
        <div className="sticky top-28 md:top-16 z-10 -mx-0 flex items-center justify-between border-b border-gray-200 bg-gray-50 pb-4 pt-0 mb-6">
          <h1 className="text-3xl font-bold">Properties</h1>
          <button
            onClick={() => setShowAddForm(!showAddForm)}
            className="btn-primary"
          >
            {showAddForm ? 'Cancel' : '+ Add Property'}
          </button>
        </div>

        {error && (
          <div className="mb-6 bg-red-50 border border-red-200 rounded-lg p-4">
            <p className="text-red-800">{error}</p>
          </div>
        )}

        {showAddForm && (
          <div className="card mb-6">
            <h2 className="text-xl font-semibold mb-4">Add New Property</h2>
            <form onSubmit={addProperty} className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Address *
                  </label>
                  <input
                    type="text"
                    required
                    value={newProperty.address}
                    onChange={(e) => setNewProperty({...newProperty, address: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                    placeholder="123 Main St"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    City
                  </label>
                  <input
                    type="text"
                    value={newProperty.city}
                    onChange={(e) => setNewProperty({...newProperty, city: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                    placeholder="San Francisco"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    State
                  </label>
                  <input
                    type="text"
                    value={newProperty.state}
                    onChange={(e) => setNewProperty({...newProperty, state: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                    placeholder="CA"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    ZIP Code
                  </label>
                  <input
                    type="text"
                    value={newProperty.zip_code}
                    onChange={(e) => setNewProperty({...newProperty, zip_code: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                    placeholder="94102"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Mortgage Account (Optional)
                  </label>
                  <select
                    value={newProperty.mortgage_account_id}
                    onChange={(e) => setNewProperty({...newProperty, mortgage_account_id: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                  >
                    <option value="">Select mortgage account...</option>
                    {mortgageAccounts.map((account) => (
                      <option key={account.id} value={account.id}>
                        {account.name} - {account.institution_name} (Balance: {formatCurrency(account.current_balance || 0)})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Manual Mortgage Balance (Optional)
                  </label>
                  <input
                    type="number"
                    value={newProperty.mortgage_balance}
                    onChange={(e) => setNewProperty({...newProperty, mortgage_balance: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                    placeholder="500000"
                  />
                  <p className="text-xs text-gray-500 mt-1">
                    Use this if you don't have a mortgage account linked, or to override the account balance
                  </p>
                </div>
              </div>
              <div className="flex gap-3">
                <button
                  type="submit"
                  className="btn-primary"
                >
                  Add Property
                </button>
                <button
                  type="button"
                  onClick={() => setShowAddForm(false)}
                  className="btn-secondary"
                >
                  Cancel
                </button>
              </div>
            </form>
          </div>
        )}

        {properties.length === 0 ? (
          <div className="card text-center py-12">
            <div className="w-16 h-16 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-4">
              <svg className="w-8 h-8 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" />
              </svg>
            </div>
            <h3 className="text-lg font-medium text-gray-900 mb-2">No properties yet</h3>
            <p className="text-gray-600 mb-4">Add your first property to start tracking its value</p>
            <button
              onClick={() => setShowAddForm(true)}
              className="btn-primary"
            >
              Add Property
            </button>
          </div>
        ) : (
          <div className="space-y-3">
            {properties.map((property) => (
              <div key={property.id} className="card">
                <div className="flex justify-between items-start mb-3">
                  <div>
                    <h3 className="text-lg font-semibold text-gray-900">{property.address}</h3>
                    <p className="text-sm text-gray-600">
                      {[property.city, property.state, property.zip_code].filter(Boolean).join(', ')}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => setEditingProperty(property.id)}
                      className="text-green-600 hover:text-green-800 text-sm font-medium"
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => refreshProperty(property.id)}
                      className="text-blue-600 hover:text-blue-800 text-sm font-medium"
                    >
                      Refresh
                    </button>
                    <button
                      onClick={() => deleteProperty(property.id)}
                      className="text-red-600 hover:text-red-800 text-sm font-medium"
                    >
                      Delete
                    </button>
                  </div>
                </div>

                {/* Edit Form */}
                {editingProperty === property.id && (
                  <div className="bg-yellow-50 p-4 rounded-lg mb-3 border border-yellow-200">
                    <h4 className="text-sm font-semibold text-yellow-800 mb-3">Edit Mortgage Information</h4>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">
                          Mortgage Account
                        </label>
                        <select
                          value={property.mortgage_account_id || ''}
                          onChange={(e) => {
                            const updatedProperty = { ...property, mortgage_account_id: e.target.value };
                            setProperties(properties.map(p => p.id === property.id ? updatedProperty : p));
                          }}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                        >
                          <option value="">Select mortgage account...</option>
                          {mortgageAccounts.map((account) => (
                            <option key={account.id} value={account.id}>
                              {account.name} - {account.institution_name} (Balance: {formatCurrency(account.current_balance || 0)})
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">
                          Manual Mortgage Balance
                        </label>
                        <input
                          type="number"
                          value={property.mortgage_balance || ''}
                          onChange={(e) => {
                            const updatedProperty = { ...property, mortgage_balance: parseFloat(e.target.value) || 0 };
                            setProperties(properties.map(p => p.id === property.id ? updatedProperty : p));
                          }}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                          placeholder="500000"
                        />
                      </div>
                    </div>
                    <div className="flex gap-3 mt-4">
                      <button
                        onClick={() => updateProperty(property.id, {
                          mortgage_account_id: property.mortgage_account_id,
                          mortgage_balance: property.mortgage_balance
                        })}
                        className="btn-primary"
                      >
                        Save Changes
                      </button>
                      <button
                        onClick={() => setEditingProperty(null)}
                        className="btn-secondary"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {/* Two Sub-Panels Layout */}
                <div className="grid grid-cols-2 gap-4 mb-3">
                  {/* Left Panel - Market Info */}
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <h4 className="text-sm font-semibold text-gray-700 mb-3">Market Information</h4>
                    
                    {/* Current Value */}
                    {property.current_value && (
                      <div className="mb-3">
                        <div className="text-xs text-gray-600 mb-1">Current Value</div>
                        <div className="text-lg font-semibold text-green-700">
                          {formatCurrency(property.current_value)}
                        </div>
                      </div>
                    )}

                    {/* Rent Estimate */}
                    {property.rent_estimate && (
                      <div className="mb-3">
                        <div className="text-xs text-gray-600 mb-1">Rent Estimate</div>
                        <div className="text-base font-medium text-gray-900">
                          {formatCurrency(property.rent_estimate)}/mo
                        </div>
                      </div>
                    )}

                    {/* Last Sold */}
                    {property.last_sold_price && (
                      <div>
                        <div className="text-xs text-gray-600 mb-1">Last Sold</div>
                        <div className="text-base font-medium text-gray-900">
                          {formatCurrency(property.last_sold_price)}
                        </div>
                        {property.last_sold_date && (
                          <div className="text-xs text-gray-500">
                            {new Date(property.last_sold_date).toLocaleDateString()}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Right Panel - Investment Info */}
                  <div className="bg-blue-50 p-4 rounded-lg">
                    <h4 className="text-sm font-semibold text-blue-700 mb-3">Investment Analysis</h4>
                    
                    {/* Property Equity */}
                    <div className="mb-3">
                      <div className="text-xs text-gray-600 mb-1">Property Equity</div>
                      <div className="text-lg font-semibold text-blue-700">
                        {(() => {
                          if (!property.current_value) return 'N/A';
                          
                          // Use mortgage account balance if linked, otherwise use manual balance
                          const mortgageBalance = property.mortgage_account_id ? 
                            accounts.find(acc => acc.id === property.mortgage_account_id)?.current_balance || 0 :
                            property.mortgage_balance || 0;
                          
                          const equity = property.current_value - mortgageBalance;
                          return formatCurrency(equity);
                        })()}
                      </div>
                      {(() => {
                        if (!property.current_value) return null;
                        
                        const mortgageBalance = property.mortgage_account_id ? 
                          accounts.find(acc => acc.id === property.mortgage_account_id)?.balance || 0 :
                          property.mortgage_balance || 0;
                        
                        if (mortgageBalance > 0) {
                          const equityPercent = (((property.current_value - mortgageBalance) / property.current_value) * 100).toFixed(1);
                          return (
                            <div className="text-xs text-blue-600 mt-1">
                              {equityPercent}% equity
                            </div>
                          );
                        }
                        return null;
                      })()}
                    </div>

                    {/* Price Appreciation */}
                    {property.current_value && property.last_sold_price && (
                      <div>
                        <div className="text-xs text-gray-600 mb-1">Appreciation Since Bought</div>
                        {(() => {
                          const appreciation = property.current_value - property.last_sold_price;
                          const appreciationPercent = (appreciation / property.last_sold_price) * 100;
                          const isGain = appreciation >= 0;
                          return (
                            <div>
                              <div className={`text-base font-semibold ${isGain ? 'text-green-600' : 'text-red-600'}`}>
                                {isGain ? '+' : ''}{formatCurrency(appreciation)}
                              </div>
                              <div className={`text-xs ${isGain ? 'text-green-600' : 'text-red-600'}`}>
                                {isGain ? '+' : ''}{appreciationPercent.toFixed(1)}%
                              </div>
                            </div>
                          );
                        })()}
                      </div>
                    )}
                  </div>
                </div>

                {/* Property Details - Compact */}
                <div className="grid grid-cols-4 gap-3 text-xs">
                  {property.bedrooms && (
                    <div className="text-center bg-gray-50 p-2 rounded">
                      <div className="text-gray-600">Beds</div>
                      <div className="font-semibold">{property.bedrooms}</div>
                    </div>
                  )}
                  {property.bathrooms && (
                    <div className="text-center bg-gray-50 p-2 rounded">
                      <div className="text-gray-600">Baths</div>
                      <div className="font-semibold">{property.bathrooms}</div>
                    </div>
                  )}
                  {property.square_feet && (
                    <div className="text-center bg-gray-50 p-2 rounded">
                      <div className="text-gray-600">Sq Ft</div>
                      <div className="font-semibold">{property.square_feet.toLocaleString()}</div>
                    </div>
                  )}
                  {property.year_built && (
                    <div className="text-center bg-gray-50 p-2 rounded">
                      <div className="text-gray-600">Built</div>
                      <div className="font-semibold">{property.year_built}</div>
                    </div>
                  )}
                </div>

                {/* Footer - Compact */}
                <div className="flex justify-between items-center pt-2 border-t border-gray-100 text-xs text-gray-500">
                  {property.zillow_url && (
                    <a
                      href={property.zillow_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-blue-600 hover:text-blue-800"
                    >
                      View on Zillow →
                    </a>
                  )}
                  {property.last_updated && (
                    <span>Updated: {new Date(property.last_updated).toLocaleDateString()}</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}