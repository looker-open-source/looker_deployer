# Changelog

## [0.4.0](https://github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.12...looker-deployer-v0.4.0) (2026-12-22)


### ⚠ BREAKING CHANGES

* Content export and import (`ldeploy content export` / `ldeploy content import`) now require the native `looker-cli` binary (>= 1.4.0) on PATH instead of Ruby `gzr`.

### Bug Fixes

* fix Pipenv.lock ([#176](https://github.com/looker-open-source/looker_deployer/issues/176)) ([b4e9f67](https://github.com/looker-open-source/looker_deployer/commit/b4e9f67f19d2759b7eaaea39db12b8848e097da1))
* replace gzr with looker-cli for content export and import ([#182](https://github.com/looker-open-source/looker_deployer/issues/182)) ([b11e883](https://github.com/looker-open-source/looker_deployer/commit/b11e88300e7c1374c46b2032fee85c92061c12ab))

## [0.3.12](https://github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.11...looker-deployer-v0.3.12) (2024-12-04)


### Bug Fixes

* Use slashes in folder names instead of division slashes added by Gazer ([#155](https://github.com/looker-open-source/looker_deployer/issues/155)) ([4af55da](https://github.com/looker-open-source/looker_deployer/commit/4af55da8712e50f8997dd4bdc6681f2b72c78d52))

## [0.3.11](https://github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.10...looker-deployer-v0.3.11) (2023-07-06)


### Bug Fixes

* deploy code response changed ([cc66c25](https://github.com/looker-open-source/looker_deployer/commit/cc66c25f423fcb20027ebe59ecf00c709bb7341e))


### Documentation

* Update README.md ([ef6d598](https://github.com/looker-open-source/looker_deployer/commit/ef6d5989fa4fe35cf9aa6b72972993ba13ac39dd))
* Update README.md for volume mounts in docker ([c63ae8c](https://github.com/looker-open-source/looker_deployer/commit/c63ae8c9fbc0e59d83ba12527b4f579a73ea87c5))

## [0.3.10](https://github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.9...looker-deployer-v0.3.10) (2023-05-22)


### Features

* Upgraded to use API 4.0 ([4f869a9](https://github.com/looker-open-source/looker_deployer/commit/4f869a9bf89d42cbedc2e902772499ca25521d7f))

## [0.3.9](https://github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.8...looker-deployer-v0.3.9) (2023-02-20)


### Features

* Add content export for dashboard and look only ([6890d04](https://github.com/looker-open-source/looker_deployer/commit/6890d044745f7becd199715b58c4be6f5e312ba1))


### Bug Fixes

* build(deps): bump cryptography from 38.0.4 to 39.0.1 ([644c0ba](https://github.com/looker-open-source/looker_deployer/commit/644c0ba20b5853b355dacbf018ed03402d53504c))
* bump setuptools from 60.10.0 to 65.5.1 ([ee32c84](https://github.com/looker-open-source/looker_deployer/commit/ee32c84f622fa8938131bf69e2cfb61bc9bad919))

## [0.3.8](https://github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.7...looker-deployer-v0.3.8) (2022-10-07)


### Bug Fixes

* target_base added to deploy_space and deploy_content ([9e73a31](https://github.com/looker-open-source/looker_deployer/commit/9e73a31dbc3e6442da8bf475ac6e1ed204367d2d))

## [0.3.7](https://github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.6...looker-deployer-v0.3.7) (2022-06-15)


### Features

* new import destinations ([#91](https://github.com/looker-open-source/looker_deployer/issues/91)) ([719011b](https://github.com/looker-open-source/looker_deployer/commit/719011b2f54f64a736853bd9e7631c698494b546))

## [0.3.6](https://github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.5...looker-deployer-v0.3.6) (2022-06-15)


### Features

* bump python version to 3.9 ([a566665](https://github.com/looker-open-source/looker_deployer/commit/a5666655dda0f3b26285a67eb6b8c68a4328bedf))

### [0.3.5](https://www.github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.4...looker-deployer-v0.3.5) (2022-05-20)


### Features

* Adding a custom user agent ([c9cb353](https://www.github.com/looker-open-source/looker_deployer/commit/c9cb353dbf2e9c42485241c2d29f2b2fc8a99d34))

### [0.3.4](https://www.github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.3...looker-deployer-v0.3.4) (2022-03-29)


### Features

* Updates for Additional Admin Functionality ([554fee8](https://github.com/looker-open-source/looker_deployer/commit/554fee8d09daaaecd1c01c70d5b4bc7f33b279f2))

### Bug Fixes

* flake8 testing ([1ca7976](https://www.github.com/looker-open-source/looker_deployer/commit/1ca7976c555a7a3625052c93ba0838790515fdbb))
* ignore c901 on specific function ([25d81d6](https://www.github.com/looker-open-source/looker_deployer/commit/25d81d631c3bdfcf4004a9cb168b452f1a49939f))

### [0.3.3](https://www.github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.2...looker-deployer-v0.3.3) (2022-03-24)


### Bug Fixes

* adjusted github action for new branch name ([9392914](https://www.github.com/looker-open-source/looker_deployer/commit/93929146f2fe5523b437cfb37398e6e31a6f6f6f))
* Updated author name, email, and license field ([f83c9f4](https://www.github.com/looker-open-source/looker_deployer/commit/f83c9f4710c21af4710ef7ddde43842bd88840cb))
* updated minimum looker-sdk version ([d8c733c](https://www.github.com/looker-open-source/looker_deployer/commit/d8c733cee8b76be7a7c6fa5d3b68cedb390d9f26))
* updated Pipfile.lock to correct security alert in dependency ([0705536](https://www.github.com/looker-open-source/looker_deployer/commit/07055362235214ff65b14f7db79d64e977aa6e7e))
* updated python dependencies ([7b12548](https://www.github.com/looker-open-source/looker_deployer/commit/7b12548f629fa891d15d8f32a6c028e5f6f17f6e))
* version to work with release-please ([2926c43](https://www.github.com/looker-open-source/looker_deployer/commit/2926c43314cea3a8f7dc1e6711249fe350992c9a))


### Documentation

* added CODE_OF_CONDUCT.md and adjusted CONTRIBUTING.md ([1b8bcab](https://www.github.com/looker-open-source/looker_deployer/commit/1b8bcab2ff833cf6735b70b5334b402e0dcd57e1))

### [0.3.2](https://www.github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.1...looker-deployer-v0.3.2) (2022-03-24)


### Bug Fixes

* adjusted github action for new branch name ([9392914](https://www.github.com/looker-open-source/looker_deployer/commit/93929146f2fe5523b437cfb37398e6e31a6f6f6f))
* Updated author name, email, and license field ([f83c9f4](https://www.github.com/looker-open-source/looker_deployer/commit/f83c9f4710c21af4710ef7ddde43842bd88840cb))
* updated Pipfile.lock to correct security alert in dependency ([0705536](https://www.github.com/looker-open-source/looker_deployer/commit/07055362235214ff65b14f7db79d64e977aa6e7e))
* version to work with release-please ([2926c43](https://www.github.com/looker-open-source/looker_deployer/commit/2926c43314cea3a8f7dc1e6711249fe350992c9a))


### Documentation

* added CODE_OF_CONDUCT.md and adjusted CONTRIBUTING.md ([1b8bcab](https://www.github.com/looker-open-source/looker_deployer/commit/1b8bcab2ff833cf6735b70b5334b402e0dcd57e1))

### [0.3.1](https://www.github.com/looker-open-source/looker_deployer/compare/looker-deployer-v0.3.0...looker-deployer-v0.3.1) (2022-03-10)


### Bug Fixes

* adjusted github action for new branch name ([9392914](https://www.github.com/looker-open-source/looker_deployer/commit/93929146f2fe5523b437cfb37398e6e31a6f6f6f))
* Updated author name, email, and license field ([f83c9f4](https://www.github.com/looker-open-source/looker_deployer/commit/f83c9f4710c21af4710ef7ddde43842bd88840cb))
* updated Pipfile.lock to correct security alert in dependency ([0705536](https://www.github.com/looker-open-source/looker_deployer/commit/07055362235214ff65b14f7db79d64e977aa6e7e))


### Documentation

* added CODE_OF_CONDUCT.md and adjusted CONTRIBUTING.md ([1b8bcab](https://www.github.com/looker-open-source/looker_deployer/commit/1b8bcab2ff833cf6735b70b5334b402e0dcd57e1))
