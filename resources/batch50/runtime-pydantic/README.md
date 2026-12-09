此目录记录本轮运行依赖与构建配方。requirements.lock.txt是实际环境的pip freeze；dpkg-lock.txt（如有）记录系统包。现存镜像的内容ID见image.json和configs/batch50/runtime-lock.json。重新联网构建可能因上游系统包漂移而不同，重建后须重新做oracle/nop控制；不把它当作逐位相同镜像。
