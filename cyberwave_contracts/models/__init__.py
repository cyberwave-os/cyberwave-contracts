"""Pydantic models generated from the contract schemas in ``cyberwave_contracts/schemas``.

Generated, not written -- this file included: run ``make -C cyberwave-contracts
models``. A model here cannot drift from the schema it came from, which is the
whole reason it exists -- the backend's ``test_contract_conformance.py`` measures
the hand-written checks against these and fails on any undeclared disagreement.

Import the model, never re-implement the rule it carries.
"""

from cyberwave_contracts.models.aerial_mission_v1 import (
    AerialMissionV1,
    MissionHome,
    MissionItem,
)
from cyberwave_contracts.models.aerial_velocity_command_v1 import (
    AerialVelocityCommandV1,
)
from cyberwave_contracts.models.common_contract_id_v1 import (
    CommonContractIdV1,
)
from cyberwave_contracts.models.common_controller_ref_v1 import (
    CommonControllerRefV1,
)
from cyberwave_contracts.models.common_controller_type_v1 import (
    CommonControllerTypeV1,
)
from cyberwave_contracts.models.common_pose_v1 import (
    CommonPoseV1,
    CommonPoseV1Position,
)
from cyberwave_contracts.models.common_quaternion_v1 import (
    CommonQuaternionV1,
)
from cyberwave_contracts.models.common_runtime_target_v1 import (
    CommonRuntimeTargetV1,
)
from cyberwave_contracts.models.common_simulation_backend_v1 import (
    CommonSimulationBackendV1,
)
from cyberwave_contracts.models.common_simulation_engine_v1 import (
    CommonSimulationEngineV1,
)
from cyberwave_contracts.models.common_vector3_v1 import (
    CommonVector3V1,
)
from cyberwave_contracts.models.environment_area_v1 import (
    EnvironmentAreaV1,
    EnvironmentAreaV1Source,
)
from cyberwave_contracts.models.environment_procedural_primitive_v1 import (
    EnvironmentProceduralPrimitiveV1,
)
from cyberwave_contracts.models.environment_settings_camera_fps_v1 import (
    EnvironmentSettingsCameraFpsV1,
)
from cyberwave_contracts.models.environment_settings_embed_v1 import (
    EnvironmentSettingsEmbedV1,
    EnvironmentSettingsEmbedV1Camera,
)
from cyberwave_contracts.models.environment_settings_geo_v1 import (
    EnvironmentSettingsGeoV1,
)
from cyberwave_contracts.models.environment_settings_missions_v1 import (
    EnvironmentSettingsMissionsV1,
    Mission,
    NavigationPlan,
    Waypoint,
    WaypointGeodeticPosition,
)
from cyberwave_contracts.models.environment_settings_pinned_layout_v1 import (
    EnvironmentSettingsPinnedLayoutV1,
    View,
)
from cyberwave_contracts.models.environment_settings_simulator_v1 import (
    EnvironmentSettingsSimulatorV1,
)
from cyberwave_contracts.models.environment_settings_twin_motion_v1 import (
    Animation,
    AnimationSteps,
    EnvironmentSettingsTwinMotionV1,
    Keyframe,
    TwinMotion,
)
from cyberwave_contracts.models.environment_settings_waypoint_collection_view_v1 import (
    Entry,
    EnvironmentSettingsWaypointCollectionViewV1,
)
from cyberwave_contracts.models.environment_update_notice_v1 import (
    EnvironmentUpdateNoticeV1,
    UpdateData,
)
from cyberwave_contracts.models.environment_waypoint_v1 import (
    EnvironmentWaypointV1,
    EnvironmentWaypointV1Frame,
)
from cyberwave_contracts.models.locomotion_velocity_command_v1 import (
    LocomotionVelocityCommandV1,
)
from cyberwave_contracts.models.policy_artifact_manifest_v1 import (
    ArtifactFile,
    PolicyArtifactManifestV1,
)
from cyberwave_contracts.models.simulation_compatibility_attestation_v1 import (
    SimulationCompatibilityAttestationV1,
    SimulationCompatibilityAttestationV1Evidence,
    SimulationCompatibilityAttestationV1Key,
    SimulationCompatibilityAttestationV1Tests,
)
from cyberwave_contracts.models.simulation_feature_profile_v1 import (
    SimulationFeatureProfileV1,
    SimulationFeatureProfileV1Limits,
    SimulationFeatureProfileV1Media,
    SimulationFeatureProfileV1Readiness,
)
from cyberwave_contracts.models.simulation_hardware_qualification_v1 import (
    SimulationHardwareQualificationV1,
    SimulationHardwareQualificationV1Checks,
)
from cyberwave_contracts.models.simulation_replay_trace_v1 import (
    ReplayTraceCameraFrameRecord,
    ReplayTraceCommandRecord,
    ReplayTraceJointSample,
    ReplayTraceLifecycleRecord,
    ReplayTraceNumericTolerance,
    ReplayTraceReadinessRecord,
    ReplayTraceSensorRecord,
    ReplayTraceStateRecord,
    ReplayTraceStateRecordBase,
    ReplayTraceStateRecordBasePose,
    ReplayTraceStateRecordBaseTwist,
    SimulationReplayTraceV1,
    SimulationReplayTraceV1Physics,
    SimulationReplayTraceV1Run,
    SimulationReplayTraceV1Runtime,
    SimulationReplayTraceV1Timing,
    SimulationReplayTraceV1Tolerances,
)
from cyberwave_contracts.models.simulation_runtime_audit_v1 import (
    RuntimeAuditMismatch,
    SimulationRuntimeAuditV1,
    SimulationRuntimeAuditV1Gpu,
    SimulationRuntimeAuditV1Physics,
)
from cyberwave_contracts.models.simulation_scene_bundle_manifest_v1 import (
    SceneBundleFile,
    SceneBundleFinding,
    SceneBundleSourceAsset,
    SimulationSceneBundleManifestV1,
    SimulationSceneBundleManifestV1Articulations,
    SimulationSceneBundleManifestV1Compatibility,
    SimulationSceneBundleManifestV1Exporter,
    SimulationSceneBundleManifestV1IdentityMap,
    SimulationSceneBundleManifestV1IdentityMapCameras,
    SimulationSceneBundleManifestV1IdentityMapJoints,
    SimulationSceneBundleManifestV1IdentityMapLinks,
    SimulationSceneBundleManifestV1IdentityMapMaterials,
    SimulationSceneBundleManifestV1IdentityMapSensors,
    SimulationSceneBundleManifestV1IdentityMapTwins,
    SimulationSceneBundleManifestV1Physics,
    SimulationSceneBundleManifestV1PhysicsIsaac,
    SimulationSceneBundleManifestV1Provenance,
    SimulationSceneBundleManifestV1ResourceEstimate,
    SimulationSceneBundleManifestV1Runtime,
    SimulationSceneBundleManifestV1Sensors,
    SimulationSceneBundleManifestV1Source,
    SimulationSceneBundleManifestV1Units,
)
from cyberwave_contracts.models.simulation_policy_manifest_v1 import (
    PolicyBinding,
    PolicyBindingPolicyConfig,
    PolicyBindingPolicyConfigNavigationCommandMinimums,
    PolicyBindingPolicyRef,
    SimulationPolicyManifestV1,
)
from cyberwave_contracts.models.source_type_envelope_v1 import (
    SourceTypeEnvelopeV1,
)
from cyberwave_contracts.models.twin_battery_v1 import (
    TwinBatteryV1,
)
from cyberwave_contracts.models.twin_command_response_v1 import (
    TwinCommandResponseV1,
)
from cyberwave_contracts.models.twin_flight_controller_v1 import (
    TwinFlightControllerV1,
    TwinFlightControllerV1Home,
    TwinFlightControllerV1Link,
    TwinFlightControllerV1Mission,
    TwinFlightControllerV1StatusTexts,
)
from cyberwave_contracts.models.twin_flight_state_v1 import (
    TwinFlightStateV1,
)

#: Contract id -> its root model. Keyed so a caller can walk the manifest
#: and find the model for each indexed contract without a second mapping
#: to keep in step with it.
MODELS_BY_CONTRACT_ID = {
    "aerial.mission.v1": AerialMissionV1,
    "aerial.velocity_command.v1": AerialVelocityCommandV1,
    "common.contract_id.v1": CommonContractIdV1,
    "common.controller_ref.v1": CommonControllerRefV1,
    "common.controller_type.v1": CommonControllerTypeV1,
    "common.pose.v1": CommonPoseV1,
    "common.quaternion.v1": CommonQuaternionV1,
    "common.runtime_target.v1": CommonRuntimeTargetV1,
    "common.simulation_backend.v1": CommonSimulationBackendV1,
    "common.simulation_engine.v1": CommonSimulationEngineV1,
    "common.vector3.v1": CommonVector3V1,
    "environment.area.v1": EnvironmentAreaV1,
    "environment.procedural_primitive.v1": EnvironmentProceduralPrimitiveV1,
    "environment.settings.camera_fps.v1": EnvironmentSettingsCameraFpsV1,
    "environment.settings.embed.v1": EnvironmentSettingsEmbedV1,
    "environment.settings.geo.v1": EnvironmentSettingsGeoV1,
    "environment.settings.missions.v1": EnvironmentSettingsMissionsV1,
    "environment.settings.pinned_layout.v1": EnvironmentSettingsPinnedLayoutV1,
    "environment.settings.simulator.v1": EnvironmentSettingsSimulatorV1,
    "environment.settings.twin_motion.v1": EnvironmentSettingsTwinMotionV1,
    "environment.settings.waypoint_collection_view.v1": EnvironmentSettingsWaypointCollectionViewV1,
    "environment.update_notice.v1": EnvironmentUpdateNoticeV1,
    "environment.waypoint.v1": EnvironmentWaypointV1,
    "locomotion.velocity_command.v1": LocomotionVelocityCommandV1,
    "policy_artifact_manifest.v1": PolicyArtifactManifestV1,
    "simulation.compatibility_attestation.v1": SimulationCompatibilityAttestationV1,
    "simulation.feature_profile.v1": SimulationFeatureProfileV1,
    "simulation.hardware_qualification.v1": SimulationHardwareQualificationV1,
    "simulation.replay_trace.v1": SimulationReplayTraceV1,
    "simulation.runtime_audit.v1": SimulationRuntimeAuditV1,
    "simulation.scene_bundle_manifest.v1": SimulationSceneBundleManifestV1,
    "simulation_policy_manifest.v1": SimulationPolicyManifestV1,
    "source_type.envelope.v1": SourceTypeEnvelopeV1,
    "twin.battery.v1": TwinBatteryV1,
    "twin.command_response.v1": TwinCommandResponseV1,
    "twin.flight_controller.v1": TwinFlightControllerV1,
    "twin.flight_state.v1": TwinFlightStateV1,
}

__all__ = [
    "AerialMissionV1",
    "AerialVelocityCommandV1",
    "Animation",
    "AnimationSteps",
    "ArtifactFile",
    "CommonContractIdV1",
    "CommonControllerRefV1",
    "CommonControllerTypeV1",
    "CommonPoseV1",
    "CommonPoseV1Position",
    "CommonQuaternionV1",
    "CommonRuntimeTargetV1",
    "CommonSimulationBackendV1",
    "CommonSimulationEngineV1",
    "CommonVector3V1",
    "Entry",
    "EnvironmentAreaV1",
    "EnvironmentAreaV1Source",
    "EnvironmentProceduralPrimitiveV1",
    "EnvironmentSettingsCameraFpsV1",
    "EnvironmentSettingsEmbedV1",
    "EnvironmentSettingsEmbedV1Camera",
    "EnvironmentSettingsGeoV1",
    "EnvironmentSettingsMissionsV1",
    "EnvironmentSettingsPinnedLayoutV1",
    "EnvironmentSettingsSimulatorV1",
    "EnvironmentSettingsTwinMotionV1",
    "EnvironmentSettingsWaypointCollectionViewV1",
    "EnvironmentUpdateNoticeV1",
    "EnvironmentWaypointV1",
    "EnvironmentWaypointV1Frame",
    "Keyframe",
    "LocomotionVelocityCommandV1",
    "MODELS_BY_CONTRACT_ID",
    "Mission",
    "MissionHome",
    "MissionItem",
    "NavigationPlan",
    "PolicyArtifactManifestV1",
    "PolicyBinding",
    "PolicyBindingPolicyConfig",
    "PolicyBindingPolicyConfigNavigationCommandMinimums",
    "PolicyBindingPolicyRef",
    "ReplayTraceCameraFrameRecord",
    "ReplayTraceCommandRecord",
    "ReplayTraceJointSample",
    "ReplayTraceLifecycleRecord",
    "ReplayTraceNumericTolerance",
    "ReplayTraceReadinessRecord",
    "ReplayTraceSensorRecord",
    "ReplayTraceStateRecord",
    "ReplayTraceStateRecordBase",
    "ReplayTraceStateRecordBasePose",
    "ReplayTraceStateRecordBaseTwist",
    "RuntimeAuditMismatch",
    "SceneBundleFile",
    "SceneBundleFinding",
    "SceneBundleSourceAsset",
    "SimulationCompatibilityAttestationV1",
    "SimulationCompatibilityAttestationV1Evidence",
    "SimulationCompatibilityAttestationV1Key",
    "SimulationCompatibilityAttestationV1Tests",
    "SimulationFeatureProfileV1",
    "SimulationFeatureProfileV1Limits",
    "SimulationFeatureProfileV1Media",
    "SimulationFeatureProfileV1Readiness",
    "SimulationHardwareQualificationV1",
    "SimulationHardwareQualificationV1Checks",
    "SimulationPolicyManifestV1",
    "SimulationReplayTraceV1",
    "SimulationReplayTraceV1Physics",
    "SimulationReplayTraceV1Run",
    "SimulationReplayTraceV1Runtime",
    "SimulationReplayTraceV1Timing",
    "SimulationReplayTraceV1Tolerances",
    "SimulationRuntimeAuditV1",
    "SimulationRuntimeAuditV1Gpu",
    "SimulationRuntimeAuditV1Physics",
    "SimulationSceneBundleManifestV1",
    "SimulationSceneBundleManifestV1Articulations",
    "SimulationSceneBundleManifestV1Compatibility",
    "SimulationSceneBundleManifestV1Exporter",
    "SimulationSceneBundleManifestV1IdentityMap",
    "SimulationSceneBundleManifestV1IdentityMapCameras",
    "SimulationSceneBundleManifestV1IdentityMapJoints",
    "SimulationSceneBundleManifestV1IdentityMapLinks",
    "SimulationSceneBundleManifestV1IdentityMapMaterials",
    "SimulationSceneBundleManifestV1IdentityMapSensors",
    "SimulationSceneBundleManifestV1IdentityMapTwins",
    "SimulationSceneBundleManifestV1Physics",
    "SimulationSceneBundleManifestV1PhysicsIsaac",
    "SimulationSceneBundleManifestV1Provenance",
    "SimulationSceneBundleManifestV1ResourceEstimate",
    "SimulationSceneBundleManifestV1Runtime",
    "SimulationSceneBundleManifestV1Sensors",
    "SimulationSceneBundleManifestV1Source",
    "SimulationSceneBundleManifestV1Units",
    "SourceTypeEnvelopeV1",
    "TwinBatteryV1",
    "TwinCommandResponseV1",
    "TwinFlightControllerV1",
    "TwinFlightControllerV1Home",
    "TwinFlightControllerV1Link",
    "TwinFlightControllerV1Mission",
    "TwinFlightControllerV1StatusTexts",
    "TwinFlightStateV1",
    "TwinMotion",
    "UpdateData",
    "View",
    "Waypoint",
    "WaypointGeodeticPosition",
]
