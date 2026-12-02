'use client'

interface InstitutionLogoProps {
  institutionLogo?: string | null
  institutionId?: string
  institutionName?: string | null
  size?: 'sm' | 'md' | 'lg'
  className?: string
}

const sizeMap = {
  sm: 'w-6 h-6',
  md: 'w-8 h-8',
  lg: 'w-12 h-12'
}

const textSizeMap = {
  sm: 'text-xs',
  md: 'text-sm',
  lg: 'text-base'
}

export function InstitutionLogo({ 
  institutionLogo, 
  institutionId, 
  institutionName,
  size = 'md',
  className = ''
}: InstitutionLogoProps) {
  const displayName = institutionName || institutionId || 'Unknown'
  const name = displayName.toLowerCase()
  
  const getFallbackColor = () => {
    if (name.includes('chase')) return '#117ACA'
    if (name.includes('bank of america') || name.includes('bofa')) return '#E31837'
    if (name.includes('wells fargo')) return '#FFCD00'
    if (name.includes('citibank') || name.includes('citi')) return '#056EAF'
    if (name.includes('capital one')) return '#FF5000'
    if (name.includes('us bank')) return '#FFCD00'
    if (name.includes('pnc')) return '#F48020'
    if (name.includes('td bank')) return '#53A745'
    if (name.includes('etrade')) return '#6633CC'
    if (name.includes('robinhood')) return '#00C805'
    if (name.includes('fidelity')) return '#00AEEF'
    if (name.includes('schwab') || name.includes('charles schwab')) return '#4D4D4D'
    if (name.includes('vanguard')) return '#FFB718'
    if (name.includes('plaid')) return '#6B46C1'
    return '#6B7280'
  }
  
  const sizeClass = sizeMap[size]
  const textSizeClass = textSizeMap[size]
  
  // If we have a logo from Plaid API, use it (this is covered by Plaid's terms of service)
  if (institutionLogo) {
    return (
      <div className={`relative ${sizeClass} flex-shrink-0 ${className}`}>
        <img
          src={`data:image/png;base64,${institutionLogo}`}
          alt={displayName}
          className={`${sizeClass} rounded object-contain bg-white`}
          style={{ minWidth: size === 'sm' ? '24px' : size === 'md' ? '32px' : '48px', minHeight: size === 'sm' ? '24px' : size === 'md' ? '32px' : '48px', display: 'block' }}
          onError={(e) => {
            // If Plaid logo fails, fall back to monogram
            const target = e.target as HTMLImageElement
            target.style.display = 'none'
            const fallback = target.nextElementSibling as HTMLElement
            if (fallback) {
              fallback.style.display = 'flex'
            }
          }}
        />
        <div 
          className={`${sizeClass} rounded-lg flex items-center justify-center text-white font-bold ${textSizeClass} hidden`}
          style={{ backgroundColor: getFallbackColor() }}
        >
          {displayName.charAt(0).toUpperCase()}
        </div>
      </div>
    )
  }
  
  // Otherwise, use simple monogram circle (fair use - our own simple representation)
  // This is fair use as we're creating our own design, not copying copyrighted logos
  return (
    <div className={`relative ${sizeClass} flex-shrink-0 ${className}`}>
      <div 
        className={`${sizeClass} rounded-lg flex items-center justify-center text-white font-bold ${textSizeClass} shadow-sm`}
        style={{ backgroundColor: getFallbackColor() }}
        title={displayName}
      >
        {displayName.charAt(0).toUpperCase()}
      </div>
    </div>
  )
}

