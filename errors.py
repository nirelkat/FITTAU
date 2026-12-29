"""One exception type for every business-rule violation.

Rule functions raise RuleError("a message a human can understand"); the routes
catch it and show the message to the user.  Nothing is written to the database
when a rule is violated.
"""


class RuleError(Exception):
    pass
