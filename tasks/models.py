from django.db import models


class Task(models.Model):
    title = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    # In the default storage: R2 through apx's presigned links.
    attachment = models.FileField(upload_to="attachments/", blank=True)
    attachment_type = models.CharField(max_length=200, blank=True)

    def as_json(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "created_at": self.created_at.isoformat(),
            "attachment": bool(self.attachment),
            "attachment_type": self.attachment_type or None,
        }


class Upgrade(models.Model):
    # One upgrade per Checkout Session, so a redelivered webhook changes nothing.
    session_id = models.CharField(max_length=255, unique=True)
    email = models.CharField(max_length=320, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Receipt(models.Model):
    """The worker's queue: one row per email to send."""

    upgrade = models.OneToOneField(Upgrade, on_delete=models.CASCADE)
    to = models.CharField(max_length=320)
    status = models.CharField(max_length=20, default="pending", db_index=True)  # pending, sent, failed
    attempts = models.IntegerField(default=0)
    email_id = models.CharField(max_length=255, blank=True)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True)


class ProcessCheck(models.Model):
    """What a process (the worker) found when it checked apx at start: names, outcomes and codes, never a value."""

    process = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    ok = models.BooleanField()
    detail = models.JSONField(default=dict)
    at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["process", "name"], name="one_check_per_process")]
