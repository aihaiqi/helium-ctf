<?php

declare(strict_types=1);

namespace Challenge\controllers;

use Challenge\DiagnosticJob;
use Challenge\ProbeInput;
use Challenge\TaskStore;
use Challenge\UserIdentity;
use Yii;
use yii\filters\auth\HttpBearerAuth;
use yii\web\BadRequestHttpException;
use yii\web\Controller;
use yii\web\ForbiddenHttpException;
use yii\web\NotFoundHttpException;
use yii\web\Response;

final class TaskController extends Controller
{
    public function behaviors(): array
    {
        return ['authenticator' => ['class' => HttpBearerAuth::class]];
    }

    public function actionReports(): array
    {
        return array_map(self::result(...), TaskStore::recent());
    }

    public function actionNew(): string
    {
        $this->requireOperator();
        return '<form id="create"><input name="target" placeholder="目标主机" required>'
            . '<input name="port" placeholder="端口" type="number" min="1" max="65535" required>'
            . '<button>开始巡检</button></form>';
    }

    public function actionCreate(): array
    {
        $this->requireOperator();
        $input = Yii::$app->request->getBodyParams();
        if (!is_array($input) || array_key_exists('runner', $input) || array_key_exists('kind', $input)) {
            throw new BadRequestHttpException('Only target and port are accepted here');
        }
        $target = $input['target'] ?? null;
        $port = $input['port'] ?? null;
        if (is_int($port)) {
            $port = (string) $port;
        }
        try {
            ProbeInput::validate($target, $port);
        } catch (\InvalidArgumentException $error) {
            throw new BadRequestHttpException($error->getMessage());
        }
        return $this->enqueue([
            'kind' => 'tcp_probe',
            'target' => $target,
            'port' => $port,
            'runner' => ['applet' => 'nc', 'argv' => ['-w', '3', $target, $port]],
        ]);
    }

    public function actionView(string $id): array
    {
        return self::result($this->load($id));
    }

    public function actionExport(string $id): array
    {
        $this->requireOperator();
        return $this->owned($id)['config'];
    }

    public function actionRetry(string $id): array
    {
        $this->requireOperator();
        $previous = $this->owned($id);
        if ($previous['config']['kind'] !== 'tcp_probe') {
            throw new ForbiddenHttpException('Task cannot be retried');
        }
        $override = Yii::$app->request->getBodyParams();
        if (!is_array($override) || count($override) > 16) {
            throw new BadRequestHttpException('Invalid retry config');
        }
        $config = array_replace_recursive($previous['config'], $override);
        if (isset($override['runner'])) {
            $config['runner'] = $override['runner'];
        }
        if (!isset($config['runner']['applet'], $config['runner']['argv'])
            || !is_string($config['runner']['applet'])
            || !is_array($config['runner']['argv'])) {
            throw new BadRequestHttpException('Invalid runner');
        }
        return $this->enqueue($config, 'busybox');
    }

    private function enqueue(array $config, string $mode = 'probe'): array
    {
        $id = bin2hex(random_bytes(12));
        $task = [
            'id' => $id,
            'owner' => (string) Yii::$app->user->id,
            'createdAt' => time(),
            'status' => 'waiting',
            'mode' => $mode,
            'config' => $config,
            'result' => null,
        ];
        TaskStore::put($id, $task);
        Yii::$app->queue->push(new DiagnosticJob([
            'taskId' => $id,
            'runner' => $config['runner'],
            'mode' => $mode,
        ]));
        Yii::$app->response->statusCode = 202;
        return ['id' => $id, 'status' => 'waiting'];
    }

    private function owned(string $id): array
    {
        $task = $this->load($id);
        if ($task['owner'] !== Yii::$app->user->id) {
            throw new ForbiddenHttpException('Not your task');
        }
        return $task;
    }

    private function load(string $id): array
    {
        $task = TaskStore::get($id);
        if ($task === null) {
            throw new NotFoundHttpException('Task not found');
        }
        return $task;
    }

    private function requireOperator(): void
    {
        $identity = Yii::$app->user->identity;
        if (!$identity instanceof UserIdentity || $identity->role !== 'operator') {
            throw new ForbiddenHttpException('Operator access required');
        }
    }

    private static function result(array $task): array
    {
        return [
            'id' => $task['id'],
            'status' => $task['status'],
            'target' => $task['config']['target'] ?? '',
            'port' => $task['config']['port'] ?? '',
            'outputPreview' => substr($task['result']['output'] ?? '', 0, 512),
            'error' => $task['result']['error'] ?? null,
        ];
    }

    public function beforeAction($action): bool
    {
        Yii::$app->response->format = $action->id === 'new' ? Response::FORMAT_HTML : Response::FORMAT_JSON;
        return parent::beforeAction($action);
    }
}
