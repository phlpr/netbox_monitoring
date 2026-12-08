"""Native serializers for object custom fields, events, and the REST API."""

from dcim.api.serializers import PlatformSerializer
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from netbox.api.fields import ChoiceField, ContentTypeField
from netbox.api.serializers import PrimaryModelSerializer
from rest_framework import serializers

from ..assets import asset_object_types, is_asset_model
from ..choices import MonitoringProfileStatusChoices
from ..models import (
    MonitoringAssetOverride,
    MonitoringCheckKey,
    MonitoringCheckRule,
    MonitoringProfile,
    MonitoringProfileAssignment,
)
from ..monitoring_schema import DEFAULTS


class MonitoringSerializerMixin:
    def validate(self, data):
        request = self.context.get("request")
        if request and not self.nested:
            for key in ("profile", "platform", "key"):
                if self.Meta.model is MonitoringAssetOverride and key == "profile":
                    continue
                related = data.get(key, getattr(self.instance, key, None) if self.instance else None)
                if related and not type(related).objects.restrict(request.user, "view").filter(pk=related.pk).exists():
                    raise serializers.ValidationError({key: "View permission is required for the selected object."})
            if self.Meta.model in (MonitoringAssetOverride, MonitoringProfileAssignment):
                ct = data.get("assigned_object_type", getattr(self.instance, "assigned_object_type", None))
                asset_id = data.get("assigned_object_id", getattr(self.instance, "assigned_object_id", None))
                if ct and asset_id:
                    if (
                        not is_asset_model(ct.model_class())
                        or not ct.model_class().objects.restrict(request.user, "view").filter(pk=asset_id).exists()
                    ):
                        raise serializers.ValidationError(
                            {"assigned_object_id": "Select a supported asset you may view."}
                        )
        return super().validate(data)

    def save(self, **kwargs):
        try:
            with transaction.atomic():
                return super().save(**kwargs)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages)


class MonitoringProfileSerializer(MonitoringSerializerMixin, PrimaryModelSerializer):
    platform = PlatformSerializer(nested=True, required=False, allow_null=True)
    status = ChoiceField(choices=MonitoringProfileStatusChoices, required=False)
    object_types = ContentTypeField(
        queryset=asset_object_types(),
        many=True,
        required=False,
    )

    class Meta:
        model = MonitoringProfile
        fields = (
            "id",
            "url",
            "display",
            "name",
            "description",
            "status",
            "object_types",
            "platform",
            "owner",
            "comments",
            "tags",
            "custom_fields",
            "created",
            "last_updated",
        )
        brief_fields = ("id", "url", "display", "name")


class MonitoringCheckKeySerializer(MonitoringSerializerMixin, PrimaryModelSerializer):
    default_parameters = serializers.SerializerMethodField()

    def get_default_parameters(self, obj) -> dict:
        from copy import deepcopy

        return deepcopy(DEFAULTS[obj.check_type])

    class Meta:
        model = MonitoringCheckKey
        fields = (
            "id",
            "url",
            "display",
            "name",
            "check_type",
            "description",
            "default_parameters",
            "owner",
            "comments",
            "tags",
            "custom_fields",
            "created",
            "last_updated",
        )
        brief_fields = ("id", "url", "display", "name", "check_type")


class MonitoringCheckRuleSerializer(MonitoringSerializerMixin, PrimaryModelSerializer):
    profile = MonitoringProfileSerializer(nested=True)
    key = MonitoringCheckKeySerializer(nested=True)
    check_type = serializers.CharField(read_only=True)

    class Meta:
        model = MonitoringCheckRule
        fields = (
            "id",
            "url",
            "display",
            "profile",
            "key",
            "check_type",
            "target",
            "parameters",
            "enabled",
            "description",
            "comments",
            "tags",
            "custom_fields",
            "created",
            "last_updated",
        )
        brief_fields = ("id", "url", "display", "key", "check_type", "target")


class MonitoringAssetOverrideSerializer(MonitoringSerializerMixin, PrimaryModelSerializer):
    key = MonitoringCheckKeySerializer(nested=True)
    check_type = serializers.CharField(read_only=True)
    assigned_object_type = ContentTypeField(queryset=asset_object_types())
    active = serializers.BooleanField(source="is_active", read_only=True)

    class Meta:
        model = MonitoringAssetOverride
        fields = (
            "id",
            "url",
            "display",
            "assigned_object_type",
            "assigned_object_id",
            "key",
            "operation",
            "check_type",
            "target",
            "parameters",
            "reason",
            "ticket",
            "expires_at",
            "enabled",
            "active",
            "description",
            "comments",
            "tags",
            "custom_fields",
            "created",
            "last_updated",
        )
        brief_fields = ("id", "url", "display", "key", "operation")


class MonitoringProfileAssignmentSerializer(MonitoringSerializerMixin, PrimaryModelSerializer):
    profile = MonitoringProfileSerializer(nested=True)
    assigned_object_type = ContentTypeField(queryset=asset_object_types())

    class Meta:
        model = MonitoringProfileAssignment
        fields = (
            "id",
            "url",
            "display",
            "assigned_object_type",
            "assigned_object_id",
            "profile",
            "weight",
            "enabled",
            "description",
            "owner",
            "comments",
            "tags",
            "custom_fields",
            "created",
            "last_updated",
        )
        brief_fields = ("id", "url", "display", "profile", "weight", "enabled")


class MonitoringAssetReferenceSerializer(serializers.Serializer):
    object_type = serializers.CharField()
    id = serializers.IntegerField()
    name = serializers.CharField()


class MonitoringProfileSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    status = serializers.ChoiceField(choices=MonitoringProfileStatusChoices)


class MonitoringAssignedProfileSerializer(MonitoringProfileSummarySerializer):
    assignment_id = serializers.IntegerField()
    weight = serializers.IntegerField()


class MonitoringDiscoveredAssetSerializer(MonitoringAssetReferenceSerializer):
    profiles = MonitoringAssignedProfileSerializer(many=True)
    config_url = serializers.URLField()


class MonitoringResolvedCheckSerializer(serializers.Serializer):
    key = serializers.CharField()
    check_type = serializers.CharField()
    target = serializers.CharField(allow_blank=True)
    parameters = serializers.DictField()
    enabled = serializers.BooleanField()
    source = serializers.DictField()


class MonitoringAssetConfigSerializer(serializers.Serializer):
    schema_version = serializers.IntegerField()
    asset = MonitoringAssetReferenceSerializer()
    configured = serializers.BooleanField()
    profiles = MonitoringAssignedProfileSerializer(many=True)
    profile = MonitoringProfileSummarySerializer(allow_null=True)
    checks = MonitoringResolvedCheckSerializer(many=True)
    config_hash = serializers.CharField()


class MonitoringEffectiveConfigSerializer(MonitoringAssetConfigSerializer):
    config_hash = serializers.CharField(required=False, help_text="Present when monitoring is configured.")
