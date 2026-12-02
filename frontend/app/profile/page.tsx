'use client'

import { useEffect, useState } from 'react'
import { api } from '@/lib/api'

interface User {
  id: string
  email: string
  name: string | null
  first_name: string | null
  tier: 'Basic' | 'Plus' | 'Pro'
  city: string | null
  zipcode: string | null
  state: string | null
  country: string | null
}

interface Collaborator {
  id: string
  owner_id: string
  collaborator_id: string
  owner_email: string
  owner_name: string | null
  owner_first_name: string | null
  collaborator_email: string
  collaborator_name: string | null
  collaborator_first_name: string | null
  access_level: string
  relationship_type: string | null
  created_at: string
  is_active: boolean
}

interface Invitation {
  id: string
  owner_id: string
  collaborator_email: string
  owner_email: string
  owner_name: string | null
  owner_first_name: string | null
  access_level: string
  relationship_type: string | null
  created_at: string
  expires_at: string
  is_accepted: boolean
}

const RELATIONSHIP_TYPES = [
  'Spouse/Partner',
  'Child',
  'Parent',
  'Sibling',
  'Financial Advisor'
]

export default function ProfilePage() {
  const [user, setUser] = useState<User | null>(null)
  const [collaborators, setCollaborators] = useState<Collaborator[]>([])
  const [invitations, setInvitations] = useState<Invitation[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  
  // Name editing
  const [editingName, setEditingName] = useState(false)
  const [nameValue, setNameValue] = useState('')
  const [updatingName, setUpdatingName] = useState(false)
  
  const [editingFirstName, setEditingFirstName] = useState(false)
  const [firstNameValue, setFirstNameValue] = useState('')
  const [updatingFirstName, setUpdatingFirstName] = useState(false)
  
  // Location editing
  const [editingLocation, setEditingLocation] = useState(false)
  const [locationValue, setLocationValue] = useState({
    city: '',
    zipcode: '',
    state: '',
    country: 'US'
  })
  const [updatingLocation, setUpdatingLocation] = useState(false)
  const [lookingUpZipcode, setLookingUpZipcode] = useState(false)
  const [locationAutoFilled, setLocationAutoFilled] = useState(false) // Track if city/state were auto-filled
  
  // Collaborator invitation
  const [newCollaboratorEmail, setNewCollaboratorEmail] = useState('')
  const [newCollaboratorAccessLevel, setNewCollaboratorAccessLevel] = useState('viewer')
  const [newCollaboratorRelationshipType, setNewCollaboratorRelationshipType] = useState('')
  const [adding, setAdding] = useState(false)
  const [showEditorConfirm, setShowEditorConfirm] = useState(false)
  const [pendingAction, setPendingAction] = useState<(() => Promise<void>) | null>(null)
  
  useEffect(() => {
    loadData()
  }, [])
  
  const loadData = async () => {
    setLoading(true)
    setError(null)
    try {
      const [userData, collabData, invitationsData] = await Promise.all([
        api.getCurrentUser(),
        api.getCollaborators(),
        api.getInvitations()
      ])
      setUser(userData)
      setCollaborators(collabData)
      setInvitations(invitationsData)
      setNameValue(userData.name || '')
      setFirstNameValue(userData.first_name || '')
      setLocationValue({
        city: userData.city || '',
        zipcode: userData.zipcode || '',
        state: userData.state || '',
        country: userData.country || 'US'
      })
      // Reset auto-fill flag when loading existing data
      setLocationAutoFilled(false)
    } catch (err: any) {
      console.error('Failed to load profile data:', err)
      setError(err.message || 'Failed to load profile data')
    } finally {
      setLoading(false)
    }
  }
  
  const handleUpdateName = async () => {
    if (!nameValue.trim()) {
      setError('Name cannot be empty')
      return
    }
    
    setUpdatingName(true)
    setError(null)
    try {
      const updated = await api.updateUserName(nameValue.trim())
      setUser(updated)
      setEditingName(false)
    } catch (err: any) {
      setError(err.message || 'Failed to update name')
    } finally {
      setUpdatingName(false)
    }
  }
  
  const handleUpdateFirstName = async () => {
    if (!firstNameValue.trim()) {
      setError('First name cannot be empty')
      return
    }
    
    setUpdatingFirstName(true)
    setError(null)
    try {
      const updated = await api.updateUserFirstName(firstNameValue.trim())
      setUser(updated)
      setEditingFirstName(false)
    } catch (err: any) {
      setError(err.message || 'Failed to update first name')
    } finally {
      setUpdatingFirstName(false)
    }
  }
  
  const handleLookupZipcode = async () => {
    const zipcode = locationValue.zipcode.trim()
    if (!zipcode || zipcode.length !== 5 || !/^\d+$/.test(zipcode)) {
      setError('Please enter a valid 5-digit US zipcode')
      return
    }
    
    setLookingUpZipcode(true)
    setError(null)
    try {
      const result = await api.lookupLocationFromZipcode(zipcode)
      setLocationValue({
        ...locationValue,
        city: result.city || '',
        state: result.state || '',
        zipcode: zipcode
      })
      setLocationAutoFilled(true) // Mark that city/state were auto-filled
    } catch (err: any) {
      setError(err.message || 'Failed to lookup location from zipcode')
    } finally {
      setLookingUpZipcode(false)
    }
  }
  
  const handleUpdateLocation = async () => {
    setUpdatingLocation(true)
    setError(null)
    try {
      const updated = await api.updateUserLocation({
        city: locationValue.city.trim() || undefined,
        zipcode: locationValue.zipcode.trim() || undefined,
        state: locationValue.state.trim() || undefined,
        country: locationValue.country || 'US'
      })
      setUser(updated)
      setEditingLocation(false)
      setLocationAutoFilled(false) // Reset auto-fill flag after save
    } catch (err: any) {
      setError(err.message || 'Failed to update location')
    } finally {
      setUpdatingLocation(false)
    }
  }
  
  const handleAccessLevelChange = (accessLevel: string) => {
    if (accessLevel === 'editor') {
      // Show confirmation dialog before changing
      setPendingAction(() => async () => {
        // This will be called after confirmation
        setNewCollaboratorAccessLevel('editor')
      })
      setShowEditorConfirm(true)
    } else {
      setNewCollaboratorAccessLevel(accessLevel)
    }
  }
  
  const handleConfirmEditorAccess = async () => {
    setShowEditorConfirm(false)
    if (pendingAction) {
      await pendingAction()
      setPendingAction(null)
    }
  }
  
  const handleCancelEditorAccess = () => {
    setShowEditorConfirm(false)
    setPendingAction(null)
  }
  
  const handleAddCollaborator = async () => {
    if (!newCollaboratorEmail.trim()) {
      setError('Email is required')
      return
    }
    
    const emailToInvite = newCollaboratorEmail.trim()
    setAdding(true)
    setError(null)
    try {
      await api.addCollaborator(
        emailToInvite,
        newCollaboratorAccessLevel,
        newCollaboratorRelationshipType || undefined
      )
      setNewCollaboratorEmail('')
      setNewCollaboratorAccessLevel('viewer')
      setNewCollaboratorRelationshipType('')
      await loadData()
      // Show success message (email is sent automatically by backend)
      alert(`Invitation sent successfully! An invitation email with a link (valid 1 day) and code (valid 5 minutes) has been sent to ${emailToInvite}. They will appear as a collaborator after accepting the invitation.`)
    } catch (err: any) {
      setError(err.message || 'Failed to add collaborator')
    } finally {
      setAdding(false)
    }
  }
  
  const handleUpdateAccessLevel = async (id: string, currentLevel: string) => {
    const newLevel = currentLevel === 'viewer' ? 'editor' : 'viewer'
    
    if (newLevel === 'editor') {
      // Show confirmation dialog
      setPendingAction(() => async () => {
        try {
          await api.updateCollaboratorAccessLevel(id, 'editor')
          await loadData()
        } catch (err: any) {
          setError(err.message || 'Failed to update access level')
        }
      })
      setShowEditorConfirm(true)
      return
    }
    
    try {
      await api.updateCollaboratorAccessLevel(id, newLevel)
      await loadData()
    } catch (err: any) {
      setError(err.message || 'Failed to update access level')
    }
  }
  
  const handleUpdateRelationshipType = async (id: string, type: string | null) => {
    try {
      await api.updateCollaboratorRelationshipType(id, type)
      await loadData()
    } catch (err: any) {
      setError(err.message || 'Failed to update relationship type')
    }
  }
  
  const handleRemoveCollaborator = async (id: string) => {
    if (!confirm('Are you sure you want to remove this collaborator?')) {
      return
    }
    
    try {
      await api.removeCollaborator(id)
      await loadData()
    } catch (err: any) {
      setError(err.message || 'Failed to remove collaborator')
    }
  }
  
  if (loading) {
    return (
      <div className="container mx-auto px-4 py-8">
        <p className="text-gray-600">Loading...</p>
      </div>
    )
  }
  
  if (error && !user) {
    return (
      <div className="container mx-auto px-4 py-8">
        <div className="card bg-red-50 border border-red-200">
          <p className="text-red-800">Error: {error}</p>
          <button onClick={loadData} className="mt-2 text-sm text-red-600 hover:text-red-800 underline">
            Retry
          </button>
        </div>
      </div>
    )
  }
  
  const ownedCollaborations = collaborators.filter(c => c.owner_id === user?.id)
  const receivedCollaborations = collaborators.filter(c => c.collaborator_id === user?.id && c.owner_id !== user?.id)
  
  return (
    <div className="container mx-auto px-4 py-8">
      <div className="sticky top-28 md:top-16 z-10 -mx-4 -mt-8 px-4 pt-8 pb-4 mb-6 border-b border-gray-200 bg-gray-50">
        <h1 className="text-3xl font-bold">Profile</h1>
      </div>
      
      {error && (
        <div className="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg">
          <p className="text-red-800 text-sm">{error}</p>
        </div>
      )}
      
      {/* User Information */}
      <div className="card mb-6">
        <h2 className="text-xl font-semibold mb-4">User Information</h2>
        
        <div className="space-y-4">
          <div>
            <label className="text-sm font-medium text-gray-700 block mb-2">Full Name</label>
            {editingName ? (
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={nameValue}
                  maxLength={80}
                  onChange={(e) => setNameValue(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      handleUpdateName()
                    } else if (e.key === 'Escape') {
                      setEditingName(false)
                      setNameValue(user?.name || '')
                      setError(null)
                    }
                  }}
                  className="flex-1 px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="Enter your full name"
                  autoFocus
                  disabled={updatingName}
                />
                <button
                  onClick={handleUpdateName}
                  disabled={updatingName || !nameValue.trim()}
                  className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
                >
                  Save
                </button>
                <button
                  onClick={() => {
                    setEditingName(false)
                    setNameValue(user?.name || '')
                    setError(null)
                  }}
                  disabled={updatingName}
                  className="px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300"
                >
                  Cancel
                </button>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <p className="flex-1 text-gray-900">{user?.name || 'Not set'}</p>
                <button
                  onClick={() => setEditingName(true)}
                  className="px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300"
                >
                  Edit
                </button>
              </div>
            )}
            {error && editingName && (
              <p className="text-red-600 text-sm mt-1">{error}</p>
            )}
          </div>
          
          <div>
            <label className="text-sm font-medium text-gray-700 block mb-2">First Name</label>
            {editingFirstName ? (
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={firstNameValue}
                  maxLength={80}
                  onChange={(e) => setFirstNameValue(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      handleUpdateFirstName()
                    } else if (e.key === 'Escape') {
                      setEditingFirstName(false)
                      setFirstNameValue(user?.first_name || '')
                      setError(null)
                    }
                  }}
                  className="flex-1 px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="Enter your first name"
                  autoFocus
                  disabled={updatingFirstName}
                />
                <button
                  onClick={handleUpdateFirstName}
                  disabled={updatingFirstName || !firstNameValue.trim()}
                  className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
                >
                  Save
                </button>
                <button
                  onClick={() => {
                    setEditingFirstName(false)
                    setFirstNameValue(user?.first_name || '')
                    setError(null)
                  }}
                  disabled={updatingFirstName}
                  className="px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300"
                >
                  Cancel
                </button>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <p className="flex-1 text-gray-900">{user?.first_name || 'Not set'}</p>
                <button
                  onClick={() => setEditingFirstName(true)}
                  className="px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300"
                >
                  Edit
                </button>
              </div>
            )}
            {error && editingFirstName && (
              <p className="text-red-600 text-sm mt-1">{error}</p>
            )}
          </div>
          
          <div>
            <label className="text-sm font-medium text-gray-700 block mb-2">Location</label>
            {editingLocation ? (
              <div className="space-y-3">
                <div>
                  <label className="text-xs text-gray-600 block mb-1">Zipcode</label>
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      value={locationValue.zipcode}
                      onChange={(e) => {
                        const value = e.target.value.replace(/\D/g, '').slice(0, 5)
                        setLocationValue({ ...locationValue, zipcode: value })
                      }}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && locationValue.zipcode.length === 5) {
                          handleLookupZipcode()
                        }
                      }}
                      className="flex-1 px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                      placeholder="Enter 5-digit zipcode"
                      disabled={updatingLocation || lookingUpZipcode}
                      maxLength={5}
                    />
                    <button
                      onClick={handleLookupZipcode}
                      disabled={updatingLocation || lookingUpZipcode || locationValue.zipcode.length !== 5}
                      className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed flex items-center justify-center min-w-[44px]"
                      title="Lookup city and state"
                    >
                      {lookingUpZipcode ? (
                        <svg className="animate-spin h-5 w-5" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                        </svg>
                      ) : (
                        <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                        </svg>
                      )}
                    </button>
                  </div>
                  <p className="text-xs text-gray-500 mt-1">Enter zipcode and click arrow to auto-fill city and state</p>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs text-gray-600 block mb-1">City</label>
                    <input
                      type="text"
                      value={locationValue.city}
                      onChange={(e) => setLocationValue({ ...locationValue, city: e.target.value })}
                      className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:bg-gray-100 disabled:cursor-not-allowed"
                      placeholder="City"
                      disabled={updatingLocation || locationAutoFilled}
                      readOnly={locationAutoFilled}
                    />
                  </div>
                  <div>
                    <label className="text-xs text-gray-600 block mb-1">State</label>
                    <input
                      type="text"
                      value={locationValue.state}
                      onChange={(e) => setLocationValue({ ...locationValue, state: e.target.value.toUpperCase().slice(0, 2) })}
                      className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:bg-gray-100 disabled:cursor-not-allowed"
                      placeholder="State"
                      disabled={updatingLocation || locationAutoFilled}
                      readOnly={locationAutoFilled}
                      maxLength={2}
                    />
                  </div>
                </div>
                <div>
                  <label className="text-xs text-gray-600 block mb-1">Country</label>
                  <select
                    value={locationValue.country}
                    onChange={(e) => setLocationValue({ ...locationValue, country: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    disabled={updatingLocation}
                  >
                    <option value="US">United States</option>
                  </select>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={handleUpdateLocation}
                    disabled={updatingLocation}
                    className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
                  >
                    Save
                  </button>
                  <button
                    onClick={() => {
                      setEditingLocation(false)
                      setLocationValue({
                        city: user?.city || '',
                        zipcode: user?.zipcode || '',
                        state: user?.state || '',
                        country: user?.country || 'US'
                      })
                      setLocationAutoFilled(false) // Reset auto-fill flag on cancel
                      setError(null)
                    }}
                    disabled={updatingLocation}
                    className="px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <div className="flex-1">
                  {user?.city || user?.state || user?.zipcode ? (
                    <p className="text-gray-900">
                      {[user.city, user.state, user.zipcode].filter(Boolean).join(', ')}
                      {user.country && user.country !== 'US' ? `, ${user.country}` : ''}
                    </p>
                  ) : (
                    <p className="text-gray-500">Not set</p>
                  )}
                </div>
                <button
                  onClick={() => setEditingLocation(true)}
                  className="px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300"
                >
                  Edit
                </button>
              </div>
            )}
            {error && editingLocation && (
              <p className="text-red-600 text-sm mt-1">{error}</p>
            )}
          </div>
          
          <div>
            <label className="text-sm font-medium text-gray-700 block mb-2">Email</label>
            <p className="text-gray-900">{user?.email}</p>
          </div>
          
          <div>
            <label className="text-sm font-medium text-gray-700 block mb-2">Tier</label>
            <p className="text-gray-900">{user?.tier}</p>
          </div>
        </div>
      </div>
      
      {/* Invite Collaborators */}
      <div className="card mb-6">
        <h2 className="text-xl font-semibold mb-4">Invite Collaborators</h2>
        
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Email Address
            </label>
            <input
              type="email"
              value={newCollaboratorEmail}
              onChange={(e) => setNewCollaboratorEmail(e.target.value)}
              placeholder="collaborator@example.com"
              className="w-full px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={adding}
            />
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Access Level
            </label>
            <select
              value={newCollaboratorAccessLevel}
              onChange={(e) => handleAccessLevelChange(e.target.value)}
              className="w-full px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={adding}
            >
              <option value="viewer">Viewer</option>
              <option value="editor">Editor</option>
            </select>
            <p className="mt-1 text-xs text-gray-500">
              {newCollaboratorAccessLevel === 'editor'
                ? 'Can view and edit accounts'
                : 'Can view accounts and transactions'}
            </p>
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Relationship Type
            </label>
            <select
              value={newCollaboratorRelationshipType}
              onChange={(e) => setNewCollaboratorRelationshipType(e.target.value)}
              className="w-full px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={adding}
            >
              <option value="">Select relationship type (optional)</option>
              {RELATIONSHIP_TYPES.map(type => (
                <option key={type} value={type}>{type}</option>
              ))}
            </select>
            <p className="text-xs text-gray-500 mt-1">
              Optional: Select the relationship type
            </p>
          </div>
          
          <button
            onClick={handleAddCollaborator}
            disabled={adding || !newCollaboratorEmail.trim()}
            className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
          >
            {adding ? 'Adding...' : 'Invite Collaborator'}
          </button>
        </div>
      </div>
      
      {/* Pending Invitations */}
      {invitations.length > 0 && (
        <div className="card mb-6">
          <h2 className="text-xl font-semibold mb-4">Pending Invitations</h2>
          <p className="text-sm text-gray-600 mb-4">
            These invitations are waiting for acceptance. Collaborators will appear here after they accept the invitation.
          </p>
          
          <div className="space-y-4">
            {invitations.map((inv) => (
              <div key={inv.id} className="p-4 border rounded-lg bg-yellow-50">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium break-all">{inv.collaborator_email}</p>
                    <div className="mt-2 space-y-1">
                      <p className="text-sm text-gray-600">
                        Access Level: <span className="font-medium">{inv.access_level === 'editor' ? 'Editor' : 'Viewer'}</span>
                      </p>
                      {inv.relationship_type && (
                        <p className="text-sm text-gray-600">
                          Relationship: <span className="font-medium">{inv.relationship_type}</span>
                        </p>
                      )}
                      <p className="text-xs text-gray-500">
                        Invited: {new Date(inv.created_at).toLocaleString()}
                      </p>
                      <p className="text-xs text-gray-500">
                        Expires: {new Date(inv.expires_at).toLocaleString()}
                      </p>
                    </div>
                  </div>
                  <span className="self-start shrink-0 px-3 py-1 bg-yellow-200 text-yellow-800 rounded-full text-xs font-medium">
                    Pending
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      
      {/* My Collaborators (invited by me) */}
      {ownedCollaborations.length > 0 && (
        <div className="card mb-6">
          <h2 className="text-xl font-semibold mb-4">My Collaborators</h2>
          
          <div className="space-y-4">
            {ownedCollaborations.map((collab) => (
              <div key={collab.id} className="p-4 border rounded-lg">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium break-all">{collab.collaborator_email}</p>
                    {collab.collaborator_name && (
                      <p className="text-sm text-gray-600">{collab.collaborator_name}</p>
                    )}
                    <div className="mt-2 space-y-2">
                      <div>
                        <label className="text-xs font-medium text-gray-700">Access Level</label>
                        <select
                          value={collab.access_level}
                          onChange={(e) => handleUpdateAccessLevel(collab.id, e.target.value === 'editor' ? 'viewer' : 'editor')}
                          className="w-full mt-1 px-3 py-1 border rounded text-sm"
                        >
                          <option value="viewer">Viewer</option>
                          <option value="editor">Editor</option>
                        </select>
                      </div>
                      <div>
                        <label className="text-xs font-medium text-gray-700">Relationship Type</label>
                        <select
                          value={collab.relationship_type || ''}
                          onChange={(e) => handleUpdateRelationshipType(collab.id, e.target.value || null)}
                          className="w-full mt-1 px-3 py-1 border rounded text-sm"
                        >
                          <option value="">None</option>
                          {RELATIONSHIP_TYPES.map(type => (
                            <option key={type} value={type}>{type}</option>
                          ))}
                        </select>
                      </div>
                    </div>
                  </div>
                  <button
                    onClick={() => handleRemoveCollaborator(collab.id)}
                    className="self-start px-3 py-1 text-sm text-red-600 hover:text-red-800 sm:ml-4"
                  >
                    Remove
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      
      {/* Collaborations (where I am a collaborator) */}
      {receivedCollaborations.length > 0 && (
        <div className="card">
          <h2 className="text-xl font-semibold mb-4">Collaborations</h2>
          
          <div className="space-y-4">
            {receivedCollaborations.map((collab) => (
              <div key={collab.id} className="p-4 border rounded-lg">
                <p className="font-medium">{collab.owner_email}</p>
                {collab.owner_name && (
                  <p className="text-sm text-gray-600">{collab.owner_name}</p>
                )}
                <p className="text-sm text-gray-600 mt-2">
                  Access Level: <span className="font-medium">{collab.access_level}</span>
                </p>
                {collab.relationship_type && (
                  <p className="text-sm text-gray-600">
                    Relationship: <span className="font-medium">{collab.relationship_type}</span>
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
      
      {/* Editor Access Confirmation Dialog */}
      {showEditorConfirm && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg p-6 max-w-md w-full mx-4">
            <h3 className="text-lg font-semibold mb-4">Confirm Editor Access</h3>
            <p className="text-gray-700 mb-6">
              Editor access allows the collaborator to view and edit accounts. Are you sure you want to grant editor access?
            </p>
            <div className="flex gap-3 justify-end">
              <button
                onClick={handleCancelEditorAccess}
                className="px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmEditorAccess}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
              >
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

