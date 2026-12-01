"""GraphQL-Dokumente für das ZEREZ-Backend.

Abgeleitet aus dem Frontend von https://www.zerez.net/units-and-certificates
(Bundle ``static/js/main.*.js``) und per Introspection verifiziert.
"""

# Felder der Übersichtstabelle ("Einheiten und Zertifikate").
UNIT_OVERVIEW_FIELDS = """
id
unitCode
modelName
category
primaryEnergySource
certificateHolderName
certificateHolderId
certificateId
certificateNumber
certificateTypeName
certificateValidityStatusName
certificateNormIssueDateDescriptions
certificateIssueDate
validityStartDate
validityEndDate
isVerified
withTG8Rev25Conformity
is4105
maxActivePower
hasActivePowerRange
minActivePowerRange
maxActivePowerRange
hasApparentPowerRange
minApparentPowerRange
maxApparentPowerRange
ratedVoltage
ratedCurrent
matrixType
hasMatrixParameters
hasActiveErrorReport
hasActiveErrorCorrection
createdAt
modifiedAt
replacedByCertificate { id certificateNumber revision }
extendedByCertificate { id certificateNumber revision }
"""

UNIT_OVERVIEW = f"""
query unitOverview($skip: Int, $take: Int, $where: UnitOverviewFilterInput, $order: [UnitOverviewSortInput!]) {{
  unitOverview(skip: $skip, take: $take, where: $where, order: $order) {{
    totalCount
    items {{ {UNIT_OVERVIEW_FIELDS} }}
  }}
}}
"""

# Verschachtelte Objekte der Einheit, die nicht automatisch per Introspection
# als Skalarfelder erfasst werden.
UNIT_NESTED_FIELDS = """
unitType { unitTypeName }
inertiaParameters { taGen taZus taGes }
matrixParameters {
  zwValues
  taMin { taValue pMinDyn pMaxDyn pGrenzNegMin pGrenzNegMax pGrenzPosMin pGrenzPosMax effectiveImpedances }
  taMax { taValue pMinDyn pMaxDyn pGrenzNegMin pGrenzNegMax pGrenzPosMin pGrenzPosMax effectiveImpedances }
  taRange { taValue pMinDyn pMaxDyn pGrenzNegMin pGrenzNegMax pGrenzPosMin pGrenzPosMax effectiveImpedances }
}
"""

UNIT_DETAIL_TEMPLATE = """
query unit($id: UUID!) {{
  unit(id: $id) {{
    {fields}
  }}
}}
"""

CERTIFICATE_FIELDS = """
id
certificateCode
certificateNumber
revision
category
primaryEnergySource
certificateIssueDate
validityStartDate
validityEndDate
restrictions
instructions
isVerified
certificateVerifiedAt
withTG8Rev25Conformity
coverSheetAsPDF
networkInterferenceTestReportAsPDF
certificateValidityStatus { certificateValidityStatusName }
certificateType { certificateTypeName }
certificateHolder { id tenantName tenantCode }
certificateBridgeCertificateNormIssueDates {
  certificateNormIssueDateId
  certificateNormIssueDate { certificateNormIssueDateDescription certificateNormIssueDate }
}
certificateBridgeSoftwareVersions {
  softwareVersionId
  softwareVersion { softwareType version description }
}
certificateFiles {
  id
  certificateFileName
  certificateFileDescription
  certificateFileStorageLocation
  certificateFileType { certificateFileTypeName }
}
certificateBridgeUnits { unitId unit { id unitCode modelName } }
replacedByCertificate { id certificateNumber revision }
extendedByCertificate { id certificateNumber revision }
"""

CERTIFICATES = f"""
query certificates($where: CertificateFilterInput, $take: Int, $skip: Int, $order: [CertificateSortInput!]) {{
  certificates(where: $where, take: $take, skip: $skip, order: $order) {{
    totalCount
    items {{ {CERTIFICATE_FIELDS} }}
  }}
}}
"""

CERTIFICATE_CHAIN = """
query certificateChainInfo($certificateId: UUID!) {
  completeCertificateChainInfo(certificateId: $certificateId) {
    certificateId
    certificateCode
    certificateNumber
    revision
    chainLevel
    currentValidityStatus
    isVerified
    transformedOn
    replacedByCertificateId
    extendedByCertificateId
  }
}
"""

CERTIFICATE_NORMS = """
query certificateNormIssueDates($take: Int, $skip: Int) {
  certificateNormIssueDates(take: $take, skip: $skip) {
    totalCount
    items { id certificateNormIssueDateDescription certificateNormIssueDate }
  }
}
"""

TYPE_FIELDS = """
query typeFields($name: String!) {
  __type(name: $name) {
    name
    kind
    fields {
      name
      description
      type { name kind ofType { name kind ofType { name kind ofType { name kind } } } }
    }
    inputFields { name }
    enumValues { name }
  }
}
"""
