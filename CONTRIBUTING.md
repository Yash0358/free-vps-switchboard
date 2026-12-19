# Contributing

Read the README and architecture notes before changing behavior. Keep cloud functionality explicitly separate from local simulations and do not describe unfinished adapters as production recovery.

1. Make a focused change and document its behavior and limitations.
2. Run the Python tests. For planner changes, also run the Node checks in the README.
3. Include meaningful regression coverage for data integrity, retries, process ownership or recovery changes.
4. Explain the problem, resulting behavior, validation, and remaining limitations in your contribution.

Never commit credentials, private keys, provider account details, runtime databases, or real user uploads. Provider claims need official sources and review dates. Do not evade free-tier rules or automate account creation or renewals against provider restrictions.

Use disposable environments for fault tests. Tests must not stop unrelated processes, scan unrelated ports, or reset a developer's saved data. New remote adapters require a documented workload, storage, authentication and fencing contract before deployment testing.
