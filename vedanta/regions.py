"""Indian growing regions for the profile dropdown.
Sources: knowindia.india.gov.in and mha.gov.in/union-territories-divisions.
"""
DEFAULT_GROWING_REGION = 'Gujarat, India'
INDIAN_STATES = (
    'Andhra Pradesh', 'Arunachal Pradesh', 'Assam', 'Bihar', 'Chhattisgarh',
    'Goa', 'Gujarat', 'Haryana', 'Himachal Pradesh', 'Jharkhand', 'Karnataka',
    'Kerala', 'Madhya Pradesh', 'Maharashtra', 'Manipur', 'Meghalaya', 'Mizoram',
    'Nagaland', 'Odisha', 'Punjab', 'Rajasthan', 'Sikkim', 'Tamil Nadu', 'Telangana',
    'Tripura', 'Uttar Pradesh', 'Uttarakhand', 'West Bengal',
)
INDIAN_UNION_TERRITORIES = (
    'Andaman and Nicobar Islands', 'Chandigarh',
    'Dadra and Nagar Haveli and Daman and Diu', 'Delhi',
    'Jammu and Kashmir', 'Ladakh', 'Lakshadweep', 'Puducherry',
)
INDIA_REGION_GROUPS = tuple(
    (label, tuple(f'{name}, India' for name in names))
    for label, names in (('States', INDIAN_STATES), ('Union territories', INDIAN_UNION_TERRITORIES))
)
INDIA_REGIONS = frozenset(region for _, regions in INDIA_REGION_GROUPS for region in regions)
